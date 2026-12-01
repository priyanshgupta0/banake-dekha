# Ep 3: TATKAL, ek chhota seat booking server

10 seats hain aur 100 log ek hi pal mein "book" dabate hain. Kya hota hai? Ye demo wahi dikhata hai: **bina lock ke server 10 seats ke liye
lagbhag 100 tickets bech deta hai. Lock lagao toh exactly 10 bikte hain aur baaki 90 ko "sold out" (409) milta hai. Lock ke saath ek waiting line
(andar max 8) lagao toh 10 bikte hain, kuch hi ko 409 milta hai aur zyadatar ko "abhi ruko" (429) milta hai.**

Ek toy booking server hai, ek SQLite file, sirf localhost par. Koi asli users nahi, koi paisa nahi, koi security nahi.

> Ye IRCTC ya kisi bhi asli booking system ka code nahi hai. Ye seekhne ke liye ek chhota demo hai; asli systems isse kahin zyada karte hain.

## Kya hai folder mein

| File | Kya karti hai |
|------|---------------|
| `booking.py` | Chhota HTTP server (`ThreadingHTTPServer` + SQLite). Ek row mein likha hai kitni seats bachi hain; `POST /book` ek seat lene ki koshish karta hai. Teen modes: `nolock` (seat count padho, 2 ms ruko, `left - 1` likho, booking insert karo), `lock` (wahi code ek `threading.Lock()` ke andar), `gate` (lock + andar max 8 requests, baaki ko `429` aur `Retry-After: 1`). `GET /health` se `ok` milta hai. |
| `demo.py` | 100 threads ek `threading.Barrier` par rukte hain aur ek saath `POST /book` bhejte hain. Teeno modes ek ke baad ek chalte hain, har baar nayi database ke saath. Apne claims `assert` bhi karta hai. |
| `terminal.txt` | Ek sample run ka output (Linux par chala). |
| `results.json` | Usi run ke saare numbers. |

## Kaise chalayein

Sirf Python 3.9+ chahiye, koi pip install nahi (standard library only).

```sh
cd ep3-tatkal
python3 demo.py
```

Ports `8701`, `8702`, `8703` khali hone chahiye. Lagbhag 3 second lagte hain. Chalne par `terminal.txt` aur `results.json` dobara likhi jaati hain.
Server akela chalana ho toh: `python3 booking.py --mode lock --port 8703`

## Kya dikhega

Teen runs, har run mein 10 seats aur 100 fake users:

1. **Bina lock (`nolock`):** sabne "seats bachi hain" padha, usse pehle ki koi likhe. Nateeja: **lagbhag 100 tickets bik gaye 10 seats ke liye** (hamare runs mein 98 ya 100), aur
   database mein `left` sirf thoda sa ghata (hamare run mein 6 dikha, har baar alag).
2. **Lock (`lock`):** ek time par ek hi request seat count badalti hai. Nateeja: **10 tickets**, baaki **90 ko 409 (sold out)**.
3. **Lock + line (`gate`):** andar max 8 requests, baaki ko turant **429 (abhi ruko)** aur `Retry-After: 1`. Nateeja: **10 tickets**,
   kuch ko 409, zyadatar ko 429.

Race condition timing par depend karti hai, isliye numbers har run mein thode alag aate hain. Is Linux machine par 12 baar chalaya
(8 runs mein teeno modes ke numbers dekhe, baaki 4 mein sirf line mode ke):

| | sample run (`terminal.txt`) | saare runs |
|---|---|---|
| no lock: tickets sold | 100 | 100 (7 baar), 98 (1 baar); har baar 10 se zyada |
| no lock: `left` in db afterwards | 6 | 2 se 7 tak, har baar alag |
| lock: tickets sold / replies | 10 / 200 x10, 409 x90 | har baar yahi |
| line: tickets sold | 10 | har baar 10 |
| line: replies | 200 x10, 409 x3, 429 x87 | 409 x1 se x4, 429 x86 se x89 (zyadatar 409 x3, 429 x87) |

Matlab idea wahi hai (bina lock ke oversell, lock se exactly 10, line ke saath zyadatar ko 429), bas exact split machine aur timing ke saath badalta hai.
Timings (second) bhi alag aate hain. Line mode isliye tez dikhta hai kyunki 86 se zyada requests darwaze par hi lauta di jaati hain; uska
req/s number speed ka comparison nahi hai.

## Oversell kyun hota hai (5 lines)

1. Har request pehle padhti hai "kitni seats bachi?", phir check karti hai `n > 0`, phir likhti hai `n - 1`. Ye teen alag step hain.
2. Padhne aur likhne ke beech thoda gap hota hai (demo mein 2 ms ka `sleep`, asli code mein network, disk ya kuch aur kaam).
3. 100 requests ek saath aati hain, toh sabne gap se pehle wahi purani value padhi ("10 bachi hain") aur sabne check pass kar liya. Ye check-then-write race hai.
4. **Lock** lagane se check aur write ek unit ban jaata hai: ek time par ek request. Dusri request ko tabhi padhne milta hai jab pehli likh chuki ho,
   isliye 11vi request ko "0 bachi" dikhta hai aur 409 milta hai. Database mein same kaam ek atomic update se bhi hota hai: `UPDATE seats SET left = left - 1 WHERE left > 0`.
5. **Waiting line** alag cheez hai: wo seats nahi bachati, bas andar ek time par max 8 requests aane deti hai aur baaki ko "abhi ruko" bolti hai,
   taaki server ke upar ek saath saara load na aaye.

## Limits

- `threading.Lock` sirf ek process ke andar kaam karta hai. Do servers hon toh check database mein jaana chahiye (upar wala `UPDATE ... WHERE left > 0`) ya kisi aur shared jagah.
- Asli waiting room aapko line mein jagah deta hai aur fair hota hai; yahan sirf "abhi ruko" bolta hai.
- Ek machine, ek SQLite file, 100 fake users. Asli Tatkal rush isse bahut bada hota hai.
