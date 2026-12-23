import {useState} from 'react'
import {AudioLines, ArrowUpRight, ArrowRight, Link2, SkipForward, Shuffle} from 'lucide-react'
import './index.css'

const tracks = ['Last Light', 'Afterglow', 'Midnight Drive']
const api = import.meta.env.VITE_SAME_ORIGIN === "1" ? "" : (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8001').replace(/\/$/, '')

export default function Login(){
  const [i,setIndex] = useState(0)
  const [help,setHelp] = useState(false)
  return <>
    <header><strong><AudioLines size={32}/>Smart Shuffle</strong>
      <button aria-expanded={help} onClick={()=>setHelp(!help)}>How it works</button>
    </header>
    {help && <aside>Connect Spotify and choose songs in order. When the first song plays, Smart Shuffle adds the next one to your queue. Try the example below without changing your playback.</aside>}
    <main>
      <section>
        <small><Shuffle size={16}/> SMART SHUFFLE 2.0</small>
        <h1>Shuffle on.<br/><em>Flow intact.</em></h1>
        <p>Keep your favourite transitions together. Link songs once and let them play in order, even on shuffle.</p>
        <div className="entry"><a href={api+'/auth/login'}>Connect with Spotify <ArrowUpRight size={21}/></a>
        <a className="tryDemo" href="/?demo=1">Explore demo <ArrowRight size={17}/></a></div>
      </section>
      <article aria-label="Example track chain">
        <div className={'art art'+i}>
          <div className="vinyl"></div>
          <div className="cover">
            <svg viewBox="0 0 300 300" aria-hidden="true">
              <defs>
                <linearGradient id="sky" x2="0" y2="1"><stop stopColor="#153239"/><stop offset=".38" stopColor="#6eaf9a"/><stop offset=".63" stopColor="#ffbc81"/><stop offset="1" stopColor="#152127"/></linearGradient>
                <filter id="dust"><feTurbulence baseFrequency=".64" numOctaves="3"/></filter>
              </defs>
              <rect width="300" height="300" fill="url(#sky)"/>
              <circle cx="183" cy="136" r="54" fill="#ffdc99"/>
              {Array.from({length:9},(_,k)=><path key={k} fill={'hsl('+(176+k*3)+' 32% '+(44-k*4)+'%)'} d={'M0 300 '+Array.from({length:151},(_,j)=>{
                const x=j*2
                return 'L'+x+' '+(142+k*15+25*Math.sin(x/58+k*.71)+9*Math.sin(x/23+k)+3*Math.cos(j/3+k)+2*Math.sin(j*35+k))
              }).join(' ')+' L300 300Z'}/>)}
              <rect width="300" height="300" filter="url(#dust)" opacity=".23"/>
              <text x="17" y="30" fill="white" fontSize="10" letterSpacing="4">SOLSTICE</text>
              <text x="16" y="277" fill="white" fontFamily="Georgia" fontSize="29" fontStyle="italic">Nightfall</text>
            </svg>
          </div>
        </div>
        <div className="queue">
          <small><Link2 size={16}/> EXAMPLE CHAIN <span>0{i+1} / 03</span></small>
          <div className="row" aria-live="polite"><div><b>{tracks[i]}</b>Solstice</div>
          <button aria-label={i===2?'Restart example':'Next example track'} onClick={()=>setIndex((i+1)%3)}><SkipForward size={20}/></button></div>
          <div className="next"><ArrowRight size={16}/>{i===2?'Chain complete · Restart example':'Up next · '+tracks[i+1]}</div>
        </div>
      </article>
    </main>
    <footer>Independent project · Unaffiliated with Spotify</footer>
  </>
}
