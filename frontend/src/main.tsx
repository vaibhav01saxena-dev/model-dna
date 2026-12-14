import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { initializeAtelierTheme } from './styles/theme';
import './styles/tokens.css';
import './styles/global.css';

initializeAtelierTheme();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
