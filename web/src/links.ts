// Each firm's current rating and price target, on StockAnalysis. A link, not
// data: its terms ban scripted collection, and Yahoo's own per-firm feed
// (yfinance upgrades_downgrades) stopped updating on 2026-11-12. /forecast/
// because /ratings/ is a 404 for thinly covered names.
export function analystRatingsUrl(ticker: string): string {
  return `https://stockanalysis.com/stocks/${ticker.toLowerCase().replace('-', '.')}/forecast/`
}
