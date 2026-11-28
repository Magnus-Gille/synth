# Spike: talande kassett (text + talande-piano-ramar)

Mål: ett band som bär **texten** plus **det som behövs för att spela upp den** som tal på FM-1
eller något likvärdigt (webbläsarens sinusbank, vilken MIDI-synt som helst).

## Vad som byggdes

`tpiano.py` (återanvänder `fm1.speak.analyse/schedule` från synth):

1. Text → **eSpeak-ng, svensk röst** (öppen, GPLv3; samma motor som redan ligger på Great Library-bandet)
   i stället för macOS `say`/Alva → 16 kHz WAV.
2. Talande piano: var 30:e ms de 8 starkaste halvtonerna (MIDI 36–108), nivå kvantiserad till 4 bit (−40…0 dB).
3. **TPF1**-format: liten header + meningar (text + startram + antal ramar) + glesa ramar (antal, [ton, nivå]…).
   Texten och ljudet ligger i samma fil och är synkade per mening.
4. Uppspelning:
   - `talande_kassett.html`: fristående spelare, inga nätverksanrop. Sinusbank i WebAudio,
     **Web MIDI direkt till FM-1** (skickar `sine_vel`-rösten som SysEx och spelar ramarna som
     `fm1 speak` gör), markerar meningen som läses och visar en pianorulle.
   - `tal_h30_n8_fm1.mid`: vanlig MIDI-fil (kanal 1, ladda `sine_vel.syx` först).
   - `tal_h30_n8_sinusbank.wav`: hur sinusbanken låter. `espeak_kalla.wav` är källan.

Kontroll: TPF1 packas upp byte-exakt (rundtur). Spelaren är testad i Chromium: inga konsolfel, och
meningsmarkeringen följer uppspelningen. Web MIDI mot riktig FM-1 är **inte** testat, eftersom ingen synt finns här.

## Storlek (29 s svensk text, 384 tecken)

| variant | xz-komprimerat | KB per minut tal |
|---|---|---|
| 30 ms, 8 toner (som `fm1 speak`) | 6 760 B | **13,7** |
| 30 ms, 6 toner | 5 448 B | 11,0 |
| 40 ms, 8 toner | 5 476 B | 11,1 |
| 30 ms, 4 toner | 4 092 B | 8,3 |
| själva texten | 360 B | ~0,7 |
| spelaren (html, inkl. data) | 12 KB | – |

Mot bandbudgeten (≈1,66 MB per C90-sida @ 4910 bps): **en C90-sida rymmer ungefär 2 timmar förrenderat tal**.
En minut tal kostar ungefär 23 s band.

## Två sätt att lägga det på bandet

- **A. Förrenderat (det här):** text + TPF1-ramar + spelare på 12 KB. Ingen motor behövs vid uppspelning,
  och det fungerar på FM-1 via MIDI. Kostar ~14 KB/min tal.
- **B. Genereras på enheten:** text + eSpeak-ng (WASM) med svensk data + analysen i JS. Svensk data
  (phondata+phonindex+phontab+intonations+sv_dict) blir 292 KB med xz. Lägg till wasm+js (~140 KB, uppskattat
  från den engelska builden) så blir det **~435 KB en gång**, och sedan kostar texten bara ~0,7 KB/min.
- **Brytpunkt ≈ 30 min tal.** Kortare inslag passar A. Hela böcker (Svenska-bandet) passar B. A och B ger samma
  ramar, så spelaren och FM-1-vägen är gemensamma.

## Öppet

- **Begriplighet med eSpeak som källa är inte mätt.** Ingen Whisper-modell gick att ladda ner här (nätet är
  blockerat). Alva gav nästan rätt mening i KB-Whisper, men eSpeak är mer robotisk, så resultatet kan bli sämre.
  Testa på Macen med `sinusbank.wav`, eller spela in FM-1 och kör den genom KB-Whisper.
- Väg B är inte byggd: eSpeak-ng sv → WASM och analysen portad till JS.
- Piper (svensk röst, bättre kvalitet) gick inte att ladda ner härifrån. Det är värt att prova som källa för A.
- Licens: eSpeak-ng är GPLv3, så källkoden ska följa med (samma mönster som Great Library).
  Ramarna i sig är data.
