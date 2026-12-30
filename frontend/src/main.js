// ------ [FRONTEND ENTRY POINT] ------
// Loads the local font and the global styles, and mounts the application.
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/600.css';
import './app.css';
import { mount } from 'svelte';
import App from './App.svelte';

export default mount(App, { target: document.getElementById('app') });
