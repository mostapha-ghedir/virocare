// Deployment configuration. apiBase = null means "auto":
//  - served on port 5500 (dev http.server)  -> http(s)://<same host>:8000
//  - otherwise                              -> same origin (frontend served together with the API)
// For a separate production frontend, set e.g. apiBase: "https://virocare-api.onrender.com"
// (and add that frontend origin to CORS_ORIGINS on the backend).
export default { apiBase: null };
