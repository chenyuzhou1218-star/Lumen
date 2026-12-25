/* CodeCAD's page: the page every project tool draws (kit/ProjectApp.jsx), with its own body for a part's sizes. kit/ is copied from tools/webkit by build.mjs. */
import { createRoot } from 'react-dom/client';
import { startMode } from './kit/bridge.js';
import { ProjectApp } from './kit/ProjectApp.jsx';
import { CadStudio } from './CadStudio.jsx';
import './kit/kit.css';
import './cad.css';

startMode();
createRoot(document.getElementById('root')).render(<ProjectApp studio={CadStudio} />);
