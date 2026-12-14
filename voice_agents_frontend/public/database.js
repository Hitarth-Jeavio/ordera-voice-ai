import {createRoot, createElement as h, useEffect, useState} from './react.js'

const pageSize = 25
const tableName = () => location.hash.slice(1) || 'restaurants'
const button = (label,onClick,disabled=false) => h('button',{onClick,disabled},label)

function Viewer() {
  const [table,setTable] = useState(tableName)
  const [data,setData] = useState(null)
  const [error,setError] = useState('')
  const [refresh,setRefresh] = useState(0)
  const [query,setQuery] = useState('')
  const [page,setPage] = useState(0)

  useEffect(()=>{
    function navigate() {
      setTable(tableName())
      setQuery('')
      setPage(0)
    }
    window.addEventListener('hashchange',navigate)
    return ()=>window.removeEventListener('hashchange',navigate)
  },[])

  useEffect(()=>{
    const controller = new AbortController()
    setError('')
    fetch('/api/database/'+encodeURIComponent(table),{signal:controller.signal})
      .then(response=>{
        if (!response.ok) throw Error('Could not open this table.')
        return response.json()
      })
      .then(result=>{if (!controller.signal.aborted) setData(result)})
      .catch(e=>{if (!controller.signal.aborted) setError(e.message)})
    return ()=>controller.abort()
  },[table,refresh])

  const ready = data?.table === table
  const needle = query.trim().toLowerCase()
  const rows = ready ? data.rows.filter(row=>!needle ||
    row.some(value=>String(value).toLowerCase().includes(needle))) : []
  const current = Math.min(page,Math.max(0,Math.ceil(rows.length/pageSize)-1))
  const start = current*pageSize
  const visible = rows.slice(start,start+pageSize)

  return h('main',null,
    h('header',null,h('b',{className:'brand'},h('img',{src:'/waveform.svg',width:34,height:34,alt:''}),'Ordera'),h('a',{href:'/'},'← Voice agent')),
    h('small',null,'LOCAL SQLITE · READ ONLY'),
    h('h1',null,'Database viewer'),
    h('div',{className:'layout'},
      h('nav',{'aria-label':'Tables'},...Object.entries(data?.counts || {}).map(([name,count])=>
        h('a',{key:name,href:'#'+name,'aria-current':table===name?'page':undefined},
          name,h('span',null,count)))),
      h('section',null,
        h('div',{className:'bar'},h('h2',null,table),button('Refresh',()=>setRefresh(r=>r+1))),
        error ? h('p',{role:'alert'},error,' ',h('a',{href:'#restaurants'},'Open restaurants')) :
        !ready ? h('p',null,'Loading…') :
        h('div',null,
          h('input',{type:'search',placeholder:'Search this table',value:query,'aria-label':'Search this table',
            onChange:e=>{setQuery(e.target.value);setPage(0)}}),
          h('div',{className:'grid',tabIndex:0},
            h('table',{'aria-label':table},
              h('thead',null,h('tr',null,...data.columns.map(name=>h('th',{key:name,scope:'col'},name)))),
              h('tbody',null,...visible.map(row=>h('tr',{key:row[0]},...row.map((value,i)=>
                h('td',{key:i},value===null?h('em',null,'NULL'):String(value)))))))),
          !rows.length && h('p',null,needle?'No matching rows.':'This table is empty.'),
          h('div',{className:'bar'},h('p',{'aria-live':'polite'},
            rows.length ? (start+1)+'–'+(start+visible.length)+' of '+rows.length : '0 rows'),
            button('Previous',()=>setPage(current-1),current===0),
            button('Next',()=>setPage(current+1),start+pageSize>=rows.length)),
          data.columns.some(name=>name.endsWith('_cents')) &&
            h('p',null,'Amounts ending in _cents are stored in paise. 100 paise = ₹1.')))))
}
createRoot(document.querySelector('#root')).render(h(Viewer))
