# Regions, Search Queries, and Chain Filters

## Tier 1: Turo Markets (Default)

Turo officially operates in five countries:

| Country | ISO | Priority Regions / Metros |
|---|---|---|
| United States | `US` | All 50 states; top metros: Los Angeles, Miami, Orlando, Las Vegas, Phoenix, Dallas, Houston, Austin, Atlanta, Denver, Seattle, San Francisco, San Diego, New York/NJ, Boston, Chicago, Honolulu/Maui, Salt Lake City, Portland, Nashville, Charlotte, Tampa, Washington DC |
| Canada | `CA` | Turo provinces/territory: Alberta (Calgary, Edmonton), British Columbia (Vancouver, Victoria, Kelowna), Ontario (Toronto, Ottawa, Mississauga, Hamilton), Quebec (Montreal, Quebec City), Nova Scotia (Halifax), New Brunswick (Moncton, Saint John), Newfoundland and Labrador (St. John's), Prince Edward Island (Charlottetown), Yukon (Whitehorse); also Manitoba (Winnipeg) and Saskatchewan (Saskatoon, Regina) |
| Australia | `AU` | New South Wales (Sydney, Byron Bay), Victoria (Melbourne), Queensland (Brisbane, Gold Coast, Cairns, Sunshine Coast), Western Australia (Perth), South Australia (Adelaide), Tasmania (Hobart, Launceston), ACT (Canberra), Northern Territory (Darwin) |
| United Kingdom | `GB` | England (London, Manchester, Birmingham, Bristol, Leeds, Liverpool, Brighton, Oxford, Cambridge), Scotland (Edinburgh, Glasgow, Inverness), Wales (Cardiff), Northern Ireland (Belfast) |
| France | `FR` | Paris / Ile-de-France, Lyon, Marseille, Nice / Cote d'Azur, Bordeaux, Toulouse, Nantes, Strasbourg, Lille, Montpellier |

## Tier 2: Western Europe (English Spoken / ESL)

| Country | ISO | Priority Metros |
|---|---|---|
| Ireland | `IE` | Dublin, Cork, Galway, Shannon, Killarney |
| Netherlands | `NL` | Amsterdam, Rotterdam, Utrecht, Eindhoven, The Hague |
| Germany | `DE` | Berlin, Munich, Frankfurt, Hamburg, Cologne, Dusseldorf, Stuttgart |
| Belgium | `BE` | Brussels, Antwerp, Ghent, Bruges |
| Switzerland | `CH` | Zurich, Geneva, Basel, Bern, Lausanne |
| Austria | `AT` | Vienna, Salzburg, Innsbruck, Graz |
| Spain | `ES` | Madrid, Barcelona, Malaga, Palma de Mallorca, Valencia, Seville, Alicante, Tenerife |
| Portugal | `PT` | Lisbon, Porto, Faro / Algarve, Funchal / Madeira |
| Italy | `IT` | Milan, Rome, Florence, Venice, Naples, Palermo, Olbia / Sardinia |
| Sweden | `SE` | Stockholm, Gothenburg, Malmo |
| Norway | `NO` | Oslo, Bergen, Tromso, Stavanger |
| Denmark | `DK` | Copenhagen, Aarhus, Billund |

## Search Query Templates

Use these templates with Serper, Brave, Google CSE, or `search_web` to find independent operators while excluding global chains and OTAs:

### General Independent Local
- `independent car rental "{city}" -hertz -avis -enterprise -budget -sixt -europcar -expedia -kayak`
- `local car rental company "{city}" "{region}" email OR contact`
- `family owned car rental "{region}"`
- `local car hire "{city}" -rentalcars -kayak -expedia -sixt -europcar` (UK, AU, IE, EU)

### Niche & Specialty
- `exotic luxury car rental "{city}"`
- `van rental OR campervan rental local "{city}"`
- `rideshare OR weekly car rental "{city}"`
- `airport independent car rental "{city}"`
- `location voiture independant "{city}"` (France / Quebec)
- `autovermietung lokal "{city}"` (Germany / Austria / Switzerland)
- `alquiler coches local "{city}"` (Spain)
- `autoverhuur lokaal "{city}"` (Netherlands / Belgium)

## Chain and Aggregator Exclusion List

Exclude major multinational rental chains, P2P marketplaces, and OTA aggregators from discovery results:

### Domains
- `hertz.com`, `avis.com`, `avis.ca`, `avis.co.uk`, `avis.com.au`, `avis.fr`
- `budget.com`, `budget.ca`, `budget.co.uk`, `budget.com.au`
- `enterprise.com`, `enterprise.ca`, `enterprise.co.uk`, `enterprise.fr`
- `nationalcar.com`, `alamo.com`, `sixt.com`, `sixt.co.uk`, `sixt.fr`, `sixt.de`
- `thrifty.com`, `dollar.com`, `europcar.com`, `europcar.co.uk`, `europcar.fr`, `europcar.com.au`
- `zipcar.com`, `turo.com`, `getaround.com`, `drivy.com`, `ubercarshare.com`
- `kayak.com`, `expedia.com`, `rentalcars.com`, `discovercars.com`, `skyscanner.com`, `priceline.com`, `hotwire.com`, `orbitz.com`, `tripadvisor.com`, `yelp.com`, `yellowpages.com`, `facebook.com`, `instagram.com`, `linkedin.com`, `reddit.com`, `wikipedia.org`, `google.com`, `maps.google.com`

### Brand Names (exact/prefix match in OSM tags)
- Hertz, Avis, Enterprise, National, Alamo, Sixt, Thrifty, Dollar, Europcar, Zipcar, Budget (corporate only; keep local licensees if desired via `--include-licensees`), Keddy, Goldcar, Firefly, Flizzr, InterRent, Virtuo, Miles, Share Now, Free2move.
