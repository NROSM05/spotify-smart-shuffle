import {useState} from 'react'
import {SkipForward, Link2} from 'lucide-react'
import {tracks} from './demoData'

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
