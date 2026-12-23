import {useState} from 'react'
import {SkipForward, Link2} from 'lucide-react'

const albums = [
  ['Solstice','Nightfall','#ffda91','#186b69','Last Light','Afterglow','Midnight Drive'],
  ['Iris Vale','Prism','#fbc9e4','#673c92','Soft Focus','Glass Garden','In Orbit'],
  ['North Pier','Salt Air','#ffad6b','#a43c32','Tide Lines','Sea Glass','High Water']
]

function cover(light, dark, n) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240">
    <defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="${dark}"/><stop offset="1" stop-color="${light}"/></linearGradient></defs>
    <rect width="240" height="240" fill="url(#g)"/>
    <circle cx="${160-n*36}" cy="96" r="50" fill="${light}"/>
    ${Array.from({length:7},(_,i)=>`<path d="M0 ${110+i*16} Q${68+n*40} ${200-i*4} 240 ${80+i*22} V240 H0Z" fill="${dark}" opacity=".72"/>`).join('')}
    <path d="M20 212h65m-65 6h32" stroke="white" stroke-width="2"/></svg>`
  return 'data:image/svg+xml,'+encodeURIComponent(svg)
}

const tracks = albums.flatMap(([artist,album,a,b,...names],i)=>
  names.map((name,j)=>({id:'sample'+(3*i+j),artist,album,name,artwork:cover(a,b,i)})))
const ids = (...indices)=>indices.map(i=>tracks[i].id)
const examples = [
  {id:1,name:'Night drive',enabled:true,tracks:ids(0,1,2)},
  {id:2,name:'Slow mornings',enabled:true,tracks:ids(3,6,7)},
  {id:3,name:'Deep space',enabled:false,tracks:ids(4,5)}
]

// Every demo request stays in this module. Refreshing restores the examples.
let nextId = examples.length+1
export async function sampleRequest(path,method,data){
  if(path==='/auth/me')return {id:'demo',display_name:'Guest'}
  if(path.startsWith('/tracks/'))return tracks.find(t=>path==='/tracks/'+t.id)
  if(path.startsWith('/search/tracks?')){
    const q=new URLSearchParams(path.split('?')[1]).get('q').toLowerCase()
    return {tracks:tracks.filter(t=>(t.name+' '+t.artist).toLowerCase().includes(q))}
  }
  if(method==='GET' && path.endsWith('/chains'))return examples
  if(method==='POST' && path.endsWith('/chains'))return {...data,id:nextId++,enabled:true}
  if(method==='PUT')return {...data,id:Number(path.split('/').at(-1))}
  if(method==='PATCH')return data
  if(method==='DELETE')return
  throw new Error('Unsupported demo action')
}

export function DemoPlayer({chains}){
  const [id,setId]=useState(tracks[0].id)
  const song=tracks.find(t=>t.id===id)
  const chain=chains?.find(c=>c.enabled && c.tracks.slice(0,-1).includes(id))
  const next=chain && tracks.find(t=>t.id===chain.tracks[chain.tracks.indexOf(id)+1])
  return <div className="player preview">
    <img src={song.artwork} alt=""/>
    <div>
      <small><Link2 size={17}/>QUEUE SIMULATOR</small>
      <h2>{song.name}</h2>{song.artist}
      <p aria-live="polite">{next?'Up next · '+next.name+' — '+chain.name:'No enabled transition for this song.'}</p>
      <div className="demoControls">
        <select aria-label="Choose sample song" value={id} onChange={e=>setId(e.target.value)}>
          {tracks.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <button className="mint" onClick={()=>setId(next?.id || tracks[0].id)}>
          <SkipForward size={17}/>{next?'Next song':'Back to start'}
        </button>
      </div>
    </div>
  </div>
}
