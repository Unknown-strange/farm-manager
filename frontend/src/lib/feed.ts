/** Feed is stored in kilograms and shown in bags. */
export const KG_PER_BAG = 50

/** e.g. 480 → "9 bags and 30 kg" */
export const formatFeed = (kg: number): string => {
  const total = Math.round(Math.abs(kg) * 100) / 100
  const bags = Math.floor(total / KG_PER_BAG)
  const rest = Math.round((total - bags * KG_PER_BAG) * 100) / 100
  const parts = []
  if (bags) parts.push(`${bags} ${bags === 1 ? 'bag' : 'bags'}`)
  if (rest || !bags) parts.push(`${rest} kg`)
  return (kg < 0 ? 'minus ' : '') + parts.join(' and ')
}
