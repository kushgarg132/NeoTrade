import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, createRoutesFromElements, Route, RouterProvider } from 'react-router-dom'
import { GoogleOAuthProvider } from '@react-oauth/google'
import './index.css'
import './utils/navDirection.js'
import App, { appRoutes } from './App.jsx'
import { AuthProvider } from './context/AuthContext.jsx'
import { ThemeProvider } from './context/ThemeContext.jsx'

// A data router built from App's routes, all under the App shell: only data routes pass
// viewTransition through, so <Link viewTransition> really runs startViewTransition.
const router = createBrowserRouter(createRoutesFromElements(
  <Route element={<ThemeProvider><AuthProvider><App /></AuthProvider></ThemeProvider>}>
    {appRoutes}
  </Route>,
));

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <GoogleOAuthProvider clientId={import.meta.env.VITE_GOOGLE_CLIENT_ID}>
      <RouterProvider router={router} />
    </GoogleOAuthProvider>
  </StrictMode>,
)

// Installable app: register the service worker in production builds only, so
// the dev server never serves a cached shell over hot reload.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  });
}
