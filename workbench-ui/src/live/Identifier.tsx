import {useState} from 'react'

// Display only. Keep the exact identifier on the original controls for version-bound operations.
export function Identifier({label,value}:{label:string;value?:string|null}){
  const [revealed,show]=useState<string>()
  if(!value)return null
  const expanded=value===revealed
  return <span className="ls-identifier">
    <button type="button" aria-label={label} aria-expanded={expanded} onClick={()=>show(expanded?undefined:value)}>{label}</button>
    {expanded&&<code>{value}</code>}
  </span>
}
