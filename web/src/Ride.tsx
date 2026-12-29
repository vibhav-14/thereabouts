import type { Trip } from './link'
import { Languages, LINK, useRetold } from './Languages'
import { startThere } from './share'

interface Props {
  trip: Trip
  phrases: string[]
  close: boolean
}

/** What the person who was sent a link sees: the place, and the way in their language. */
export function Ride({ trip, phrases, close }: Props) {
  const told = useRetold(trip.area, trip.steps, trip.add, trip.language)
  return (
    <div className="arrive">
      <h2 className="text-3xl leading-tight font-bold">{trip.placed || close ? 'The place is here' : 'It is somewhere around here'}</h2>
      <p className="mt-1 leading-snug text-soft">
        {trip.placed
          ? 'The person who sent this put the pin here.'
          : close
            ? `Most likely within ${trip.radius} m of the pin.`
            : `The pin is a rough guess, within about ${trip.radius} m. Call them if you get lost.`}
      </p>
      <Languages label="Read in" original="English" told={told} />
      {!told.language && phrases.length > 0 && (
        <ol className="mt-3 list-inside list-decimal leading-snug marker:text-soft">
          {phrases.map((phrase, i) => (
            <li key={i} className="py-0.5">
              {phrase}
            </li>
          ))}
        </ol>
      )}
      {told.problem && (
        <p role="alert" className="mt-3 font-semibold text-stop">
          {told.problem}
        </p>
      )}
      <a href={startThere(trip.pin)} target="_blank" rel="noreferrer" className="button button-main mt-3 h-14 w-full text-xl">
        Start in Google Maps
      </a>
      <a href={`/?${new URLSearchParams({ area: trip.area })}`} className={`${LINK} mt-2 inline-block py-2`}>
        Send your own directions
      </a>
    </div>
  )
}
