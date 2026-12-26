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
  `POST /api/answer` takes a yes, no or not sure and moves the pin. `POST /api/say` speaks our question.
  `/api/listen` takes live sound from the microphone and sends back the words.
- `src/reply.ts`: understands "haan", "nahi" and "pata nahi"
- `src/useMic.ts` and `public/mic.js`: the microphone
- `src/LiveMap.tsx`: the map, dots, circle and pin
- `src/tiles.ts`: the street map. Around Indiranagar it uses the copy in `public/map`, and further out it uses OpenFreeMap
- `save-map.sh`: makes that copy again from [Protomaps](https://docs.protomaps.com). Only needed to refresh it
- `src/App.tsx`: the panel

Browsers only allow the microphone on `localhost` or an `https` address.

Directions and recordings are not stored or logged.
