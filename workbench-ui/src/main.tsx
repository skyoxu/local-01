import { createRoot } from 'react-dom/client'
import { Workbench } from './Shell.tsx'
import { preview,answer } from './examples.ts'
import './layout.css'
import './chat.css'
createRoot(document.getElementById('root')!).render(<Workbench product={preview} exchange={answer}/>)
