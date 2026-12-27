import {useEffect, useState} from 'react'
import {AudioLines, ChevronDown, ArrowDown, Pencil, ArrowUp, Disc3, LogOut, Plus, Link2, Trash2, X} from 'lucide-react'
import Login from './Login'
import './dashboard.css'

import {DemoPlayer} from './Demo'
import {sampleRequest} from './demoData'

const demo = new URLSearchParams(window.location.search).get('demo') === '1'

async function api(path, method='GET', data) {
  if(demo)return sampleRequest(path,method,data)
  const r = await fetch((import.meta.env.VITE_SAME_ORIGIN === '1' ? '' : '/api')+path, {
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
function SongField({song, move, last, index, change, remove, exit}) {
  const [results, setResults] = useState([])
  const [status, setStatus] = useState('')
  const [loading, setLoading] = useState(false)
  const selected = typeof song === 'object'
  const label = 'Song ' + (index + 1)
  async function search() {
    if (loading || selected || !song.trim() || (!demo && trackID(song))) return
    setLoading(true)
    setResults([])
    setStatus('Searching Spotify…')
    try {
      const data = await api('/search/tracks?q=' + encodeURIComponent(song.trim()))
      setResults(data.tracks)
      setStatus(data.tracks.length ? '' : 'No tracks found. Try adding the artist.')
    } catch (err) {
      if (err.message === '401') return exit(null)
      setStatus(err.message === '429' ? 'Spotify is busy. Try again later or paste a link.' :
        'Search unavailable. Paste a Spotify track link instead.')
    } finally {
      setLoading(false)
    }
  }
  function update(value) {
    setStatus('')
    setResults([])
    change(value)
  }
  return <div className="picker">
    <div className="order">
      Song {index+1}
      <button type="button" disabled={!index} aria-label={'Move '+label+' up'} onClick={()=>move(-1)}><ArrowUp size={17}/></button>
      <button type="button" disabled={last} aria-label={'Move '+label+' down'} onClick={()=>move(1)}><ArrowDown size={17}/></button>
    </div>
    <div className="song">
      {selected ? <>
        <Track song={song}/>
        <button type="button" onClick={()=>update('')}>Change</button>
      </> : <>
        <input aria-label={label} placeholder={label+(demo?' · Title or artist':' · Title, artist or link')} value={song}
          maxLength={500} required disabled={loading} onChange={e=>update(e.target.value)}
          onKeyDown={e=>{
            if(e.key==='Enter'){ e.preventDefault(); search() }
          }}/>
        {!demo && trackID(song) ? <small>LINKED</small> :
          <button type="button" disabled={loading || !song.trim()} onClick={search}>Search</button>}
      </>}
      {remove && <button type="button" aria-label={'Remove '+label} onClick={remove}><X/></button>}
    </div>
    <div role="status">{status}</div>
    {results.map(t=><button key={t.id} type="button" className="result" onClick={()=>update(t)}>
      <Track song={t}/><Plus size={18}/>
    </button>)}
  </div>
}

function SavedChain({chain}) {
  const Row=demo?'div':'a'
  const [songs, setSongs] = useState({})
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    if (!expanded) return
    const id = chain.tracks.find(key => !(key in songs))
    if (!id) return
    let active = true
    api('/tracks/' + encodeURIComponent(id))
      .catch(() => null)
      .then(song => {
        if (active) setSongs(prev => ({...prev, [id]: song}))
      })
    return () => { active = false }
  }, [expanded, chain.tracks, songs])

  return <details className="saved" onToggle={event => setExpanded(event.currentTarget.open)}>
    <summary><Link2 size={20}/><strong>{chain.name}</strong>
      <span>{chain.tracks.length} songs</span><ChevronDown size={18}/>
    </summary>
    <ol>
      {chain.tracks.map((id, i) => {
        const song = songs[id]
        return <li key={id}>
          {i > 0 && <ArrowDown size={15} aria-hidden="true"/>}
          <Row className="trackRow" {...(demo?{}:{href:'https://open.spotify.com/track/'+encodeURIComponent(id),target:'_blank',rel:'noreferrer'})}>
            <span>{String(i+1).padStart(2,'0')}</span>
            {song?.artwork ? <img width="52" height="52" src={song.artwork} alt=""/> : <Disc3 size={52}/>}
            <div><strong>{song?.name || (id in songs ? 'Track unavailable' : 'Loading track…')}</strong>
              <small>{song?.artist || (demo?'':'Open in Spotify')}</small></div>
            {!demo && <span aria-hidden="true">↗</span>}
          </Row>
        </li>
      })}
    </ol>
  </details>
}

function Track({song}) {
  return <div className="hit">
    {song.artwork && <img width="48" height="48" alt="" src={song.artwork}/>}
    <div><strong>{song.name}</strong>{[song.artist,song.album].filter(Boolean).join(' · ')}</div>
  </div>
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
  if(!user)return <>{offline && <div role="alert">We couldn’t check your Spotify connection. Refresh to try again or explore the demo.</div>}<Login/></>
  return <Dashboard user={user} exit={setUser}/>
}

function Dashboard({user,exit}) {
  const path='/users/'+user.id+'/chains'
  const [firstChainId,setFirstChainId]=useState(null)
  const [chains,setChains]=useState(null)
  const [track,setTrack]=useState()
  const [edit,setEdit]=useState(false)
  const [songs,setSongs]=useState([{key:0,value:''},{key:1,value:''}])
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    if(demo)return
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
  function toggleChain(chain){
    run(async()=>{
      const state=await api(path+'/'+chain.id+'/enabled','PATCH',{enabled:!chain.enabled})
      setChains(list=>list.map(c=>c.id===chain.id?{...c,enabled:state.enabled}:c))
    })
  }
  function startEdit(chain){
    setError('')
    setEdit(chain)
    setSongs(chain.tracks.map((id,key)=>({key,value:{id,name:'Loading track…'}})))
    requestAnimationFrame(()=>document.querySelector('.desk input[name="title"]')?.focus())
  }
  useEffect(()=>{
    if (!edit?.tracks) return
    let live=true
    async function load(){
      for(const id of edit.tracks){
        const info=await api('/tracks/'+encodeURIComponent(id)).catch(()=>({name:'Spotify track '+id}))
        if (!live) return
        setSongs(list=>list.map(item=>item.value?.id===id?{...item,value:{...info,id}}:item))
      }
    }
    load()
    return ()=>{live=false}
  },[edit])
  function moveSong(index,offset){
    setSongs(list=>{
      const next=[...list]
      const [item]=next.splice(index,1)
      next.splice(index+offset,0,item)
      return next
    })
  }
  function save(e){
    e.preventDefault()
    const name=e.target.elements.title.value.trim()
    const tracks=songs.map(({value})=>typeof value==='string'?trackID(value):value.id)
    if(demo && songs.some(s=>typeof s.value==='string'))return setError('Select each song from the sample results.')
    if(!name || tracks.some(id=>!id))return setError('Name your chain and select a result or paste a link for each song.')
    if(new Set(tracks).size!==tracks.length)return setError('Use each song only once in a chain.')
    run(async()=>{
      const chain=edit.id
        ? await api(path+'/'+edit.id,'PUT',{name,tracks})
        : await api(path,'POST',{name,tracks})
      if(demo && edit.id)chain.enabled=edit.enabled
      if(!demo && !edit.id && chains.length===0)setFirstChainId(chain.id)
      setChains(edit.id?chains.map(c=>c.id===edit.id?chain:c):[chain,...chains]);setEdit(false);setSongs([{key:0,value:''},{key:1,value:''}])
    })
  }
  const firstChain=chains?.find(c=>c.id===firstChainId)
  return <>
    <header><strong><AudioLines size={32}/>Smart Shuffle</strong>
      {demo?<a className="exitDemo" href="/">Exit demo</a>:<button onClick={()=>run(async()=>{await api('/auth/logout','POST');exit(null)})} disabled={busy}><LogOut size={17}/>Log out</button>}
    </header>
    <div className="desk">
      {demo?<><small>INTERACTIVE DEMO</small>
        <h1>Try Smart Shuffle</h1>
        <p>Switch off Night drive to see the queue change, or build your own chain. Sample songs only. Refresh to reset.</p>
        <DemoPlayer chains={chains}/>
      </>:<>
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
      </>}
      <div className="bar"><h2>My chains</h2>
        <button className="mint" disabled={busy||!chains} onClick={()=>{setSongs([{key:0,value:''},{key:1,value:''}]);setEdit(!edit);setError('')}}>{edit?<><X/>Cancel</>:<><Plus/>Create chain</>}</button>
      </div>
      {edit && <form onSubmit={save}><fieldset className="draft" disabled={busy}>
        <label>Chain name<input name="title" defaultValue={edit.name || ''} placeholder="Late night drive" required maxLength={255}/></label>
        <p>{demo?'Search for Solstice, Iris Vale or North Pier and select songs in playback order.':'Search by song or artist, or paste a Spotify link. Add tracks in playback order.'}</p>
        {songs.map(({key,value},i)=><SongField key={key} song={value} move={offset=>moveSong(i,offset)} last={i===songs.length-1} index={i} exit={exit}
          change={next=>setSongs(list=>list.map(item=>item.key===key?{key,value:next}:item))}
          remove={songs.length>2?()=>setSongs(list=>list.filter(item=>item.key!==key)):null}/>)}
        <div className="bar"><button type="button" onClick={()=>setSongs([...songs,{key:Math.max(...songs.map(item=>item.key))+1,value:''}])}>+ Add song</button><button disabled={busy} className="mint">{edit.id?'Save changes':'Save chain'}</button></div>
      </fieldset></form>}
      {error&&<p role="alert">{error}</p>}
      {!chains&&!error&&<p>Loading chains…</p>}
      {!edit && chains?.length===0 && (demo
        ? <p>Choose Create chain to pair two sample songs.</p>
        : <section className="firstPair">
            <h2>Try your first pair</h2>
            <ol>
              <li>Choose <span style={{fontWeight:700}}>Create chain</span> and give your pair a name.</li>
              <li>Pick two songs in the order you want to hear them, then save.</li>
              <li>Play the first song in Spotify and check your queue for the second.</li>
            </ol>
            <p>Songs you queued manually can play first. For a back-to-back test, start with an empty manual queue.</p>
          </section>)}
      {!edit && firstChain?.enabled && <section className="firstPair" role="status">
        <h2>Your first chain is on</h2>
        <p>Start the first song in Spotify, then check your queue. Songs already in the queue keep their place.</p>
        <a href={'https://open.spotify.com/track/'+encodeURIComponent(firstChain.tracks[0])} target="_blank" rel="noreferrer">Open first song in Spotify ↗</a>
        <p>Switch this chain off to stop future additions. Logging out leaves it on.</p>
      </section>}
      {chains?.map(c=><div className="chain" key={c.id}>
        <SavedChain chain={c}/>
        <div className="chainActions">
        <button type="button" className="chainSwitch" role="switch" aria-checked={c.enabled}
          aria-label={'Automatic queueing for '+c.name} disabled={busy||!!edit}
          onClick={()=>toggleChain(c)}>
          <span aria-hidden="true"/>{c.enabled?'On':'Off'}
        </button>
        <button disabled={busy||!!edit} aria-label={'Edit '+c.name} onClick={()=>startEdit(c)}><Pencil size={18}/></button>
        <button disabled={busy||!!edit} aria-label={'Delete '+c.name} onClick={()=>{if(window.confirm('Delete '+c.name+'?'))run(async()=>{await api(path+'/'+c.id,'DELETE');setChains(chains.filter(x=>x.id!==c.id))})}}><Trash2 size={19}/></button></div>
      </div>)}
    </div>
    <footer>{demo?'Simulation only · No audio or Spotify connection':'Logging out ends this session. Saved chains can still run in the background.'}</footer>
  </>
}
