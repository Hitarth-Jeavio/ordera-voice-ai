import {createRoot, createElement as h, useState, useRef, useEffect} from './react.js'
import {liveSession} from './voice.js'
import {recordScreen} from './recording.js'

async function request(path, body) {
  const response = await fetch(path, body && {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  })
  if (!response.ok) throw Error('Request failed (' + response.status + '). Please try again.')
  return response.json()
}
const button = (label, onClick, disabled=false, className='') =>
  h('button',{type:'button', onClick, disabled, className},label)
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition

function App() {
  const [token, setToken] = useState(() => sessionStorage.token || '')
  const [error, setError] = useState('')
  async function login(access_token) {
    try {
      const data = await request('/auth', {access_token})
      sessionStorage.token = data.access_token
      setToken(data.access_token)
      setError('')
    } catch (e) { setError(e.message) }
  }
  return h('main',null,
    h('header',null,h('b',{className:'brand'},h('img',{src:'/waveform.svg',width:34,height:34,alt:''}),'Ordera'),
      h('a',{href:'/database',target:'_blank',rel:'noopener',style:{marginLeft:'auto'}},'View SQLite ↗'),
      token && button('Sign out',()=>{
      delete sessionStorage.token
      setToken('')
    })),
    token ? h(Conversation,{token}) :
    h('section',{className:'login'},
      h('small',null,'RESTAURANT ASSISTANT'),
      h('h1',null,'Welcome to Ordera'),
      h('p',null,'Explore the menu, find a table or place a demo order by voice or text.'),
      h('form',{onSubmit:e=>{e.preventDefault();login(e.target.elements.token.value)}},
        h('input',{name:'token',type:'password',placeholder:'Access token','aria-label':'Access token',required:true}),
        h('button',{className:'primary'},'Sign in')),
      button('Try with a demo token',()=>login('demo')),
      error && h('p',{role:'alert'},error)))
}

function Conversation({token}) {
  const [live,setLive] = useState(null)
  const demoRestaurant = useRef(null)
  const [demo,setDemo] = useState(false)
  const [status,setStatus] = useState('Ready')
  const [lines,setLines] = useState([])
  const [draft,setDraft] = useState('')
  const [error,setError] = useState('')
  const [capture,setCapture] = useState(null)
  const [clips,setClips] = useState([])
  const [busy,setBusy] = useState(false)
  const session = useRef(null), log = useRef(null), recognition = useRef(null)
  const active = useRef(true), recorder = useRef(null), urls = useRef(new Set())
  const connected = ['Listening','Muted'].includes(status)
  useEffect(()=>{
    request('/health').then(data=>setLive(data.live === true)).catch(e=>setError(e.message))
    function close() {
      session.current?.stop()
      recognition.current?.abort()
      recorder.current?.stop()
      window.speechSynthesis?.cancel()
    }
    window.addEventListener('pagehide', close)
    return ()=>{
      active.current=false
      window.removeEventListener('pagehide',close)
      close()
      urls.current.forEach(url=>URL.revokeObjectURL(url))
    }
  },[])
  useEffect(()=>{log.current.scrollTop=log.current.scrollHeight},[lines])
  function line(role,content) { setLines(old=>[...old,{role,content}]) }
  function end(message='') {
    session.current?.stop()
    session.current=null
    setStatus('Ready')
    setError(message)
  }
  function start() {
    setError('')
    setStatus('Connecting…')
    try {
      session.current=liveSession(token,muted=>setStatus(muted?'Muted':'Listening'),line,end,()=>setStatus('Reconnecting…'))
    } catch(e) { end(e.message) }
  }
  async function send(text) {
    const content=text.trim()
    if (!content || busy || (!live && !demo)) return
    setError('')
    setDraft('')
    if (live) {
      try { session.current.send(content) } catch { end('Disconnected. Start a new session.') }
      return
    }
    line('user',content)
    setBusy(true)
    try {
      const result=await request('/demo',{access_token:token,content,restaurant_id:demoRestaurant.current})
      demoRestaurant.current=result.restaurant_id
      if (!active.current) return
      line('assistant',result.content)
      if (window.speechSynthesis) {
        speechSynthesis.cancel()
        speechSynthesis.speak(new SpeechSynthesisUtterance(result.content))
      }
    } catch(e) { setError(e.message) }
    finally { setBusy(false) }
  }
  function dictate() {
    if (recognition.current) return recognition.current.stop()
    window.speechSynthesis?.cancel()
    setError('')
    const mic=new Recognition()
    recognition.current=mic
    mic.lang='en-US'
    mic.onresult=e=>{if(active.current) send(e.results[0][0].transcript)}
    mic.onerror=e=>setError('Speech input unavailable ('+e.error+'). Try typing instead.')
    mic.onend=()=>{recognition.current=null;setStatus('Ready')}
    mic.start()
    setStatus('Listening')
  }
  async function record() {
    if (capture) return capture.stop()
    try {
      const controller=await recordScreen(blob=>{
        if (!active.current) return
        const url=URL.createObjectURL(blob)
        urls.current.add(url)
        setClips(old=>[...old,{url,name:'Ordera-'+Date.now()+(blob.type.includes('mp4')?'.mp4':'.webm')}])
        setCapture(null)
        recorder.current=null
      })
      if (!active.current) return controller.stop()
      recorder.current=controller
      setCapture(controller)
    } catch(e) { setError(e.message) }
  }
  if (live===false && !demo) {
    return h('section',null,
      h('small',null,'LIVE VOICE UNAVAILABLE'),
      h('h1',null,'Deepgram key missing'),
      h('p',null,'Set DEEPGRAM_API_KEY in voice_agents_backend/.env and restart the server.'),
      button('Check again',()=>window.location.reload(),false,'primary'),
      h('p',null,'The optional demo uses scripted commands and your browser’s voice.'),
      button('Use scripted demo',()=>setDemo(true)))
  }
  const disabled=busy || live===null || (live ? !connected : status==='Listening')
  return h('section',null,
    h('small',null,live===null?'CONNECTING':live?'DEEPGRAM VOICE AGENT':'DEMO · SAMPLE ORDERS ONLY'),
    h('h1',null,'How can I help?'),
    h('div',{className:'wave '+(status==='Listening'?'moving':'')},...Array.from({length:43},(_,i)=>
      h('i',{key:i,style:{height:(6+Math.abs(Math.sin(i*1.21))*62*Math.sin(i*Math.PI/42))+'px',animationDelay:(i*-0.08)+'s'}}))),
    h('div',{className:'controls'},
      live ? (status==='Ready' ? button('Start voice session',start,false,'primary') :
        [button('End session',()=>end()),connected && button(status==='Muted'?'Unmute':'Mute',()=>{
          session.current.mute(status!=='Muted')
          setStatus(status==='Muted'?'Listening':'Muted')
        })]) : live===false && Recognition && button(status==='Listening'?'Stop listening':'Speak',dictate,busy,'primary'),
      live===false && window.speechSynthesis && button('Stop audio',()=>speechSynthesis.cancel()),
      navigator.mediaDevices?.getDisplayMedia && window.MediaRecorder && button(capture?'Stop recording':'Record screen',record)),
    h('p',{role:'status'},status),
    h('small',null,'Transcripts are saved on this server. Avoid sharing sensitive information.'),
    error && h('p',{role:'alert'},error),
    h('article',{ref:log,role:'log'},lines.length===0 ? h('p',null,'Ask about a dish or try one of these questions.') :
      lines.map(({role,content},key)=>h('div',{key,className:role},h('strong',null,role==='user'?'You':'Ordera'),content))),
    h('div',{className:'controls'},...['List restaurants','Show the menu','Table for 2','Desserts'].map(t=>button(t,()=>send(t),disabled))),
    h('form',{onSubmit:e=>{e.preventDefault();send(draft)}},
      h('input',{value:draft,onChange:e=>setDraft(e.target.value),placeholder:'Type a message…','aria-label':'Message'}),
      h('button',{className:'primary',disabled:disabled||!draft.trim()},'Send ↑')),
    clips.length>0 && h('p',null,'Download recordings before leaving this session.'),
    clips.map(({url,name})=>h('div',{key:url},h('a',{href:url,download:name},name),button('Delete',()=>{
      urls.current.delete(url)
      URL.revokeObjectURL(url)
      setClips(old=>old.filter(c=>c.url!==url))
    }))))
}
createRoot(document.querySelector('#root')).render(h(App))
