# The web page

React, TypeScript, Tailwind and MapLibre. Needs Node 22 or newer, and your Sarvam key in `.env`.

```
cd web && npm install && npm run build && cd ..
uv run uvicorn thereabouts.server:app
```

Then open http://localhost:8000. While changing the page, run `npm run dev` in `web/` as well and use the
address it prints. It sends `/api` requests to the server on port 8000.

- `src/thereabouts/server.py`: the server. `GET /api/start` gives the first dots and the examples.
  `POST /api/locate` gives the dots, pin and circle after each phrase.
- `src/LiveMap.tsx`: the map, dots, circle and pin
- `src/App.tsx`: the panel

Directions are not stored or logged.
