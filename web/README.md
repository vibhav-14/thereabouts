# The web page

React, TypeScript, Tailwind and MapLibre. Needs Node 22 or newer, and your Sarvam key in `.env`.

```
cd web && npm install && npm run build && cd ..
uv run uvicorn thereabouts.server:app
```

Then open http://localhost:8000. While changing the page, run `npm run dev` in `web/` as well and use the
address it prints. It sends `/api` requests to the server on port 8000.

- `src/thereabouts/server.py`: the server. `GET /api/start` gives the first dots and examples of an area.
  `POST /api/locate` gives the dots, pin and circle after each phrase, and the way to the pin.
  `POST /api/answer` takes a yes, no or not sure and moves the pin. `POST /api/say` speaks our question.
  `POST /api/open` gives the phrases and the way for a rider's link.
  `POST /api/clear` checks whether the words alone lead to the pin. `POST /api/retell` writes the directions in
  Kannada or Hindi, and `POST /api/retell/voice` speaks them.
  `/api/whatsapp` takes messages from Meta.
  `/api/listen` takes live sound from the microphone and sends back the words, with the
  landmarks it notices in them.
  Each of them takes the `area`, such as `lajpat-nagar`, and uses Indiranagar without one.
- `src/reply.ts`: understands "haan", "nahi" and "pata nahi"
- `src/useMic.ts` and `public/mic.js`: the microphone, and sending a voice note down the same line
- `src/note.ts`: opens a voice note
- `src/LiveMap.tsx`: the map, dots, circle, pin, the way and the names of landmarks
- `src/Result.tsx`: the result, the clear check, languages and sending
- `src/Languages.tsx`: the directions in Kannada or Hindi, with their voice clip
- `src/link.ts`: writes and reads the link for a rider
- `src/Ride.tsx`: what the rider sees
- `src/share.ts`: the message for WhatsApp
- `src/tiles.ts`: the street map. In our areas it uses the copy in `public/map`, and anywhere else it uses OpenFreeMap
- `save-map.sh`: saves the streets of one area from [Protomaps](https://docs.protomaps.com), inside its box in `src/saved.json`
- `src/App.tsx`: the panel

A link can open an area directly: http://localhost:8000/?area=lajpat-nagar

Browsers only allow the microphone on `localhost` or an `https` address.

Directions and recordings are not stored or logged.
