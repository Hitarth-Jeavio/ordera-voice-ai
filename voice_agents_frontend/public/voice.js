export function liveSession(token, onReady, onLine, onError, onRetry = () => {}) {
  const ctx = new AudioContext({sampleRate: 16000})
  const playing = new Set()
  let stream, socket, stopped = false, muted = false, next = 0
  let retryTimer, retries = 0, agentSpeaking = false
  function interrupt() {
    for (const source of playing) source.stop()
    playing.clear()
    agentSpeaking = false
    next = 0
  }
  function stop() {
    if (stopped) return
    stopped = true
    clearTimeout(retryTimer)
    interrupt()
    socket?.close()
    stream?.getTracks().forEach(track => track.stop())
    if (ctx.state !== 'closed') ctx.close()
  }
  function fail(message) {
    if (stopped) return
    stop()
    onError(message)
  }
  async function connect() {
    await ctx.resume()
    await ctx.audioWorklet.addModule('/mic.js')
    if (stopped) return
    stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true, noiseSuppression:true}})
    if (stopped) return stop()
    const mic = new AudioWorkletNode(ctx, 'microphone')
    ctx.createMediaStreamSource(stream).connect(mic).connect(ctx.destination)
    openSocket(mic)
  }
  function openSocket(mic) {
    if (stopped) return
    const url = new URL('/ws', location.href)
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
    url.searchParams.set('token', token)
    socket = new WebSocket(url)
    socket.binaryType = 'arraybuffer'
    socket.onclose = event => {
      if (stopped) return
      mic.port.onmessage = null
      interrupt()
      if ([4001,4003].includes(event.code) || retries >= 3) {
        fail(event.reason || 'Connection closed. Start a new session.')
        return
      }
      retries++
      onRetry()
      retryTimer = setTimeout(()=>openSocket(mic), 1000)
    }
    socket.onmessage = ({data}) => {
      if (stopped) return
      if (typeof data === 'string') {
        const event = JSON.parse(data)
        if (event.type === 'SettingsApplied') {
          retries = 0
          mic.port.onmessage = frame => {
            if (stopped || muted || socket.readyState !== 1 || socket.bufferedAmount >= 64000) return
            // Match the original PCM16 peak gate while the speaker is active.
            if (agentSpeaking || playing.size) {
              const pcm = new Int16Array(frame.data)
              let peak = 0
              for (let i=0; i<pcm.length; i+=16) peak = Math.max(peak, Math.abs(pcm[i]))
              if (peak < 3000) return
              interrupt()
            }
            socket.send(frame.data)
          }
          onReady(muted)
        }
        if (event.type === 'ConversationText') onLine(event.role, event.content)
        if (event.type === 'AgentAudioDone') agentSpeaking = false
        if (event.type === 'UserStartedSpeaking') interrupt()
        if (event.type?.toLowerCase() === 'error') fail(event.description || event.message || 'Agent error')
        return
      }
      if (!data.byteLength) return
      agentSpeaking = true
      const pcm = new Int16Array(data)
      const buffer = ctx.createBuffer(1, pcm.length, 24000)
      buffer.copyToChannel(Float32Array.from(pcm, n => n / 32768), 0)
      const source = ctx.createBufferSource()
      source.buffer = buffer
      source.connect(ctx.destination)
      playing.add(source)
      source.onended = () => playing.delete(source)
      next = Math.max(next, ctx.currentTime)
      source.start(next)
      next += buffer.duration
    }
  }
  connect().catch(error => fail(error.message))
  return {
    stop,
    mute(value) {
      muted = value
      stream.getAudioTracks().forEach(track => track.enabled = !value)
    },
    send(content) {
      interrupt()
      socket.send(JSON.stringify({type:'InjectUserMessage', content}))
    }
  }
}
