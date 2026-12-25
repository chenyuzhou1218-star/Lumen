import { createRoot } from 'react-dom/client';
import { App } from './App.jsx';
import { watchMotion } from './motion.js';
import './styles.css';
import './settings.css';

window.lumenMotion = watchMotion();
createRoot(document.getElementById('root')).render(<App />);
