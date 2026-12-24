import type { Messages } from './messages'
import type { Verdict } from './score'
import type { TileData } from './Tiles'

// Colour carries the result, so a screen reader is told it in words.
export function screenTiles(vs: Verdict[], m: Messages): TileData[] {
  return vs.map((v) => ({ id: v.system, name: v.system, figure: v.figure, strength: v.strength, spoken: `${v.label}${v.pass ? m.alsoPasses : ''}` }))
}
