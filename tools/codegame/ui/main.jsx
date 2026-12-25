/* CodeGame's page: the page every project tool draws (kit/ProjectApp.jsx), with its own body where the game can be tuned and played. kit/ is copied from tools/webkit by build.mjs. */
import { createRoot } from 'react-dom/client';
import { startMode } from './kit/bridge.js';
import { ProjectApp } from './kit/ProjectApp.jsx';
import { GameStudio } from './GameStudio.jsx';
import './kit/kit.css';
import './game.css';

startMode();
createRoot(document.getElementById('root')).render(<ProjectApp studio={GameStudio} />);
