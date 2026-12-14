import { registerRootComponent } from 'expo';

// Defines the background refresh task; must be imported at startup, before any UI.
import './src/alerts';
import App from './App';

registerRootComponent(App);
