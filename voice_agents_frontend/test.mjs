import assert from 'node:assert/strict'
import test from 'node:test'
import {liveSession} from './public/voice.js'

test('microphone clips and frames PCM samples',async()=>{
  globalThis.AudioWorkletProcessor=class {}
  let mic, data
  globalThis.registerProcessor=(_,Processor)=>{mic=new Processor()}
  await import('./public/mic.js')
  mic.port={postMessage:frame=>{data=new Int16Array(frame)}}
  mic.process([[[2,-2,0.5,...Array(317).fill(0)]]])
  assert.equal(data.length,320)
  assert.deepEqual([...data.slice(0,3)],[32767,-32768,16384])
})

test('live session gates audio, sends text and releases mic',async()=>{
  let socket, mic, stopped=false, ready=false
  let cleared=0, source, retrying=false
  const track={stop(){stopped=true}}
  globalThis.location={href:'http://localhost'}
  Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}})
  globalThis.AudioContext=class {
    audioWorklet={addModule:async()=>{}}
    currentTime=0
    createBuffer(){return {copyToChannel(){},duration:0.1}}
    createBufferSource(){
      source={connect(){},start(){},stop(){cleared++}}
      return source
    }
    resume(){}
    close(){}
    createMediaStreamSource(){return {connect:node=>node}}
  }
  globalThis.AudioWorkletNode=class {
    constructor(){mic=this}
    port={}
    connect(){}
  }
  globalThis.WebSocket=class {
    constructor(){socket=this}
    bufferedAmount=0
    readyState=1
    sent=[]
    send(msg){this.sent.push(msg)}
    close(){}
  }
  const session=liveSession('test',muted=>{ready=muted?'muted':true},()=>{},assert.fail,()=>{retrying=true})
  await new Promise(resolve=>setImmediate(resolve))
  socket.onmessage({data:'{"type":"SettingsApplied"}'})
  assert.ok(ready)
  mic.port.onmessage({data:123})
  session.mute(true)
  mic.port.onmessage({data:456})
  session.send('menu')
  assert.deepEqual(socket.sent,[123,'{"type":"InjectUserMessage","content":"menu"}'])
  session.mute(false)
  const quiet = new Int16Array([2999]).buffer
  const speech = new Int16Array([-7000]).buffer
  socket.onmessage({data:quiet})
  mic.port.onmessage({data:quiet})
  assert.equal(socket.sent.length,2)
  socket.onmessage({data:'{"type":"AgentAudioDone"}'})
  mic.port.onmessage({data:quiet})
  assert.equal(socket.sent.length,2)
  for (let i=0;i<7;i++) mic.port.onmessage({data:speech})
  assert.equal(cleared,0)  // brief loud sound (e.g. echo) must not interrupt
  mic.port.onmessage({data:speech})
  assert.equal(cleared,1)  // sustained speech does
  assert.equal(socket.sent.at(-1),speech)
  socket.onmessage({data:quiet})
  socket.onmessage({data:'{"type":"UserStartedSpeaking"}'})
  assert.equal(cleared,2)
  socket.onmessage({data:quiet})
  socket.onmessage({data:'{"type":"AgentAudioDone"}'})
  source.onended()
  mic.port.onmessage({data:quiet})
  assert.equal(socket.sent.at(-1),quiet)
  session.mute(true)
  const old=socket
  socket.onclose({code:1006})
  assert.ok(retrying)
  await new Promise(resolve=>setTimeout(resolve,1050))
  assert.notEqual(old,socket)
  socket.onmessage({data:'{"type":"SettingsApplied"}'})
  assert.equal(ready,'muted')
  mic.port.onmessage({data:speech})
  assert.deepEqual(socket.sent,[])
  session.stop()
  assert.ok(stopped)
})
