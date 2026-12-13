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
  const track={stop(){stopped=true}}
  globalThis.location={href:'http://localhost'}
  Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}})
  globalThis.AudioContext=class {
    audioWorklet={addModule:async()=>{}}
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
  const session=liveSession('test',()=>{ready=true},()=>{},assert.fail)
  await new Promise(resolve=>setImmediate(resolve))
  socket.onmessage({data:'{"type":"SettingsApplied"}'})
  assert.ok(ready)
  mic.port.onmessage({data:123})
  session.mute(true)
  mic.port.onmessage({data:456})
  session.send('menu')
  assert.deepEqual(socket.sent,[123,'{"type":"InjectUserMessage","content":"menu"}'])
  session.stop()
  assert.ok(stopped)
})
