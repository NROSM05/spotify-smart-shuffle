import {useEffect, useState} from 'react'
import {AudioLines, Disc3, LogOut, Plus, Link2, Trash2, X} from 'lucide-react'
import Login from './Login'
import './dashboard.css'

async function api(path, method='GET', data) {
  const r = await fetch('/api'+path, {
    method, cache:'no-store',
    headers: data ? {'Content-Type':'application/json'} : {},
    body: JSON.stringify(data)
  })
  if (!r.ok) throw new Error(String(r.status))
  return r.status === 204 ? null : r.json()
}
function clock(ms) {
  const seconds = Math.floor((ms || 0)/1000)
  return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')
}
function trackID(value) {
  return value.trim().match(/^(?:https:\/\/open\.spotify\.com\/(?:intl-[\w-]+\/)?track\/|spotify:track:)?([a-zA-Z0-9]{22})(?:[?#].*)?$/)?.[1]
}
export default function App() {
  const [user,setUser] = useState()
  const [offline,setOffline] = useState(false)
  useEffect(()=>{
    let active=true
    api('/auth/me').then(u=>{if(active)setUser(u)}).catch(e=>{
      if(active) {
        setUser(null)
        setOffline(e.message!=='401')
      }
    })
    return ()=>{active=false}
  },[])
  if(user===undefined)return <p>Checking Spotify session…</p>
  if(!user)return <>{offline && <div role="alert">Session unavailable. Check FastAPI on port 8001 and refresh.</div>}<Login/></>
  return <Dashboard user={user} exit={setUser}/>
}

function Dashboard({user,exit}) {
  const path='/users/'+user.id+'/chains'
  const [chains,setChains]=useState(null)
  const [track,setTrack]=useState()
  const [edit,setEdit]=useState(false)
  const [songs,setSongs]=useState(['',''])
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    let live=true, timer
    async function poll(){
      try {
        const result=await api('/playback/current')
        if(live){setTrack(result.track);setFailed(false)}
      } catch(e){
        if(live && e.message==='401'){exit(null);return}
        if(live)setFailed(true)
      }
      if(live)timer=setTimeout(poll,10000)
    }
    poll()
    return ()=>{live=false;clearTimeout(timer)}
  },[exit])
  useEffect(()=>{
    let live=true
    api(path).then(list=>{if(live)setChains(list)}).catch(e=>{
      if(live && e.message==='401')exit(null)
      else if(live)setError('Could not load chains. Refresh to retry.')
    })
    return ()=>{live=false}
  },[path,exit])
  async function run(action){
    setBusy(true);setError('')
    try{await action()}catch(e){
      if(e.message==='401')exit(null)
      else setError('Request failed. Refresh to check your changes.')
    }finally{setBusy(false)}
  }
  function save(e){
    e.preventDefault()
    const name=e.target.elements.title.value.trim()
    const tracks=songs.map(trackID)
    if(!name || tracks.some(id=>!id))return setError('Enter a name and a valid Spotify track link or ID for every song.')
    if(new Set(tracks).size!==tracks.length)return setError('Use each song only once in a chain.')
    run(async()=>{
      const chain=await api(path,'POST',{name,tracks})
      setChains([chain,...chains]);setEdit(false);setSongs(['',''])
    })
  }
  return <>
    <header><strong><AudioLines size={32}/>Smart Shuffle</strong>
      <button onClick={()=>run(async()=>{await api('/auth/logout','POST');exit(null)})} disabled={busy}><LogOut size={17}/>Log out</button>
    </header>
    <div className="desk">
      <small>YOUR LIBRARY</small>
      <h1>Hi, {user.display_name}.</h1>
      <div className="player">
        {track?.artwork?<img src={track.artwork} alt="Album cover"/>:<Disc3 size={110}/>}
        <div>
          <small><AudioLines/>{failed?'PLAYBACK UNAVAILABLE':track?.is_playing?'NOW PLAYING':track?'PAUSED':track===undefined?'CHECKING PLAYBACK':'NOT PLAYING'}</small>
          {track && !failed ? <>
            <h2>{track.name}</h2>{track.artist}
            <progress max={track.duration_ms||1} value={track.progress_ms||0}/>
            <div className="times">{clock(track.progress_ms)} <span>{clock(track.duration_ms)}</span></div>
            <a href={'https://open.spotify.com/track/'+track.id} target="_blank" rel="noreferrer">Open in Spotify ↗</a>
          </>:<p>{failed?'Retrying shortly…':'Play a song on Spotify to see it here.'}</p>}
        </div>
      </div>
      <div className="bar"><h2>My chains</h2>
        <button className="mint" disabled={busy||!chains} onClick={()=>{setEdit(!edit);setError('')}}>{edit?<><X/>Cancel</>:<><Plus/>Create chain</>}</button>
      </div>
      {edit && <form onSubmit={save}>
        <label>Chain name<input name="title" placeholder="Late night drive" required maxLength={255}/></label>
        <p>Paste Spotify song links in playback order.</p>
        {songs.map((s,i)=><div className="song" key={i}>
          <input aria-label={'Song '+(i+1)} placeholder={'Song '+(i+1)+' · Spotify link or track ID'} value={s} required onChange={e=>setSongs(songs.map((v,j)=>i===j?e.target.value:v))}/>
          {songs.length>2&&<button aria-label="Remove song" type="button" onClick={()=>setSongs(songs.filter((_,j)=>i!==j))}><X/></button>}
        </div>)}
        <div className="bar"><button type="button" onClick={()=>setSongs([...songs,''])}>+ Add song</button><button disabled={busy} className="mint">Save chain</button></div>
      </form>}
      {error&&<p role="alert">{error}</p>}
      {!chains&&!error&&<p>Loading chains…</p>}
      {chains?.length===0&&!edit&&<p>Link two or more songs to keep a transition together.</p>}
      {chains?.map(c=><div className="chain" key={c.id}>
        <Link2/><details><summary>{c.name} · {c.tracks.length} songs</summary>
          {c.tracks.map((id,i)=><a key={i} href={'https://open.spotify.com/track/'+encodeURIComponent(id)} target="_blank" rel="noreferrer">{i+1}. {id} ↗</a>)}
        </details>
        <button disabled={busy} aria-label={'Delete '+c.name} onClick={()=>{if(window.confirm('Delete '+c.name+'?'))run(async()=>{await api(path+'/'+c.id,'DELETE');setChains(chains.filter(x=>x.id!==c.id))})}}><Trash2 size={19}/></button>
      </div>)}
    </div>
    <footer>Logging out ends this session. Saved chains can still run in the background.</footer>
  </>
}
