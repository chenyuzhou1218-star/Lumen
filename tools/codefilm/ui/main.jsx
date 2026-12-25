/* CodeFilm's page: the page every project tool draws (kit/ProjectApp.jsx), with its own body for shots. kit/ is copied from tools/webkit by build.mjs. */
import { createRoot } from 'react-dom/client';
import { startMode } from './kit/bridge.js';
import { ProjectApp } from './kit/ProjectApp.jsx';
import { FilmStudio } from './FilmStudio.jsx';
import './kit/kit.css';
import './film.css';

startMode();
createRoot(document.getElementById('root')).render(<ProjectApp studio={FilmStudio} />);
