/* CodeDeck's page: the page every project tool draws (kit/ProjectApp.jsx), with its own body for slides. kit/ is copied from tools/webkit by build.mjs. */
import { createRoot } from 'react-dom/client';
import { startMode } from './kit/bridge.js';
import { ProjectApp } from './kit/ProjectApp.jsx';
import { DeckStudio } from './DeckStudio.jsx';
import './kit/kit.css';
import './deck.css';

startMode();
createRoot(document.getElementById('root')).render(<ProjectApp studio={DeckStudio} />);
