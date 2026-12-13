// Store captures only in this browser.
export async function recordScreen(done) {
  const display = await navigator.mediaDevices.getDisplayMedia({video:true, audio:true})
  try {
    const recorder = new MediaRecorder(display)
    const chunks = []
    recorder.ondataavailable = event => chunks.push(event.data)
    function stop() {
      if (recorder.state !== 'inactive') recorder.stop()
      display.getTracks().forEach(track => track.stop())
    }
    display.getVideoTracks()[0].onended = stop
    recorder.onstop = () => done(new Blob(chunks, {type:recorder.mimeType}))
    recorder.start(1000)
    return {stop}
  } catch (error) {
    display.getTracks().forEach(track => track.stop())
    throw error
  }
}
