# Ep 4: RIDER, ek chhota live-location server

Ek nakli rider 120 second tak ek banayi hui route par chalta hai. Teen "apps" usi ride par rider ka dot follow karte hain aur hum gintay hain ki har ek ko kitna padta hai.
**Har 1 second poochne wala app 121 requests bhejta hai, jinme se 85 mein kuch naya nahi hota. Har 3 second poochne wala 41 requests mein 4 locations dekh hi nahi paata aur dot 2.96 second tak late chalta hai. Push (server-sent events) mein 1 hi connection khulta hai, server sirf tab bhejta hai jab rider hilta hai, aur dot late nahi hota.**

Ek toy server hai, sirf localhost par, ek rider, ek viewer, koi asli map nahi, koi phone network nahi. Route nakli hai.

> Ye Zomato, Swiggy ya kisi bhi asli delivery app ka code nahi hai. Humein nahi pata unka kaise bana hai. Ye seekhne ke liye ek chhota demo hai; asli apps isse kahin zyada karte hain.

## Kya hai folder mein

| File | Kya karti hai |
|------|---------------|
| `rider.py` | Server (`ThreadingHTTPServer`, HTTP/1.1 keep-alive) aur nakli rider. Rider jab hilta hai tab har 2 se 4 second mein ek nayi location ("fix") deta hai (random seed fixed hai, toh ride har baar wahi rehti hai) aur 50 se 65 second tak laal batti par ruka rehta hai, tab koi fix nahi. Kul 36 fixes. `GET /location` latest fix JSON mein deta hai (polling). `GET /stream` ek connection khula rakhta hai aur har naye fix par ek event likhta hai (push). Har request aur reply ka har byte server par gina jaata hai. |
| `demo.py` | Teeno apps ek ke baad ek chalata hai, har baar nayi ride ke saath: har 1 s poocho, har 3 s poocho, push. Apne claims `assert` bhi karta hai. |
| `terminal.txt` | Real-time run (`SCALE=1`, 5 Dec 2026, Mac par) ka output, jiske numbers episode mein hain. |
| `results.json` | Usi run ke saare numbers. |
| `trace.json` | Usi run ka har reply/event apne time ke saath, taaki ride ko map par dobara chalaya ja sake. |

## Kaise chalayein

Sirf Python 3.9+ chahiye, koi pip install nahi (standard library only).

Chalane ke liye:

```sh
cd ep4-rider
python3 demo.py
```

Ye ride ko 20 guna tez chalata hai, lagbhag 20 second lagte hain. Asli time mein (120 second har run, lagbhag 6 minute):

```sh
SCALE=1 python3 demo.py
```

Ports `8801`, `8802`, `8803` khali hone chahiye. Chalne par `terminal.txt`, `results.json` aur `trace.json` dobara likhi jaati hain (toh episode wale numbers dobara dekhne hain toh git se purani file wapas le lo).
Server akela chalana ho toh: `python3 rider.py --port 8801 --scale 1`, phir `curl -N http://127.0.0.1:8801/stream`.

## Do tareeke

- **Polling:** app baar baar `GET /location` poochta hai ("rider ab kahan hai?"). Zyadatar jawab wahi hote hain jo app ke paas pehle se hai. Zyada baar poochoge toh zyada requests barbaad; kam baar poochoge toh dot der se dikhega.
- **Push (server-sent events):** app `GET /stream` ek baar kholta hai. Server connection khula rakhta hai aur nayi location tabhi likhta hai jab rider sach mein hila ho. Rider laal batti par ruka ho toh kuch nahi bheja jaata.

## Kya dikhega

Ek ride, 36 fixes, teen runs:

| ek hi 120 s ki ride, 36 fixes | har 1 s poocho | har 3 s poocho | push |
|---|---|---|---|
| requests | 121 | 41 | 1 |
| jawab jisme kuch naya nahi | 85 | 9 | 0 |
| fixes jo app ne kabhi dekhe hi nahi | 0 | 4 | 0 |
| bytes (sirf HTTP, dono taraf) | 33,273 | 11,278 | 2,603 |
| dot late, average | 0.43 s | 1.30 s | 0.00 s |
| dot late, worst | 0.98 s | 2.96 s | 0.00 s |

(Ye `terminal.txt` wala real-time run hai.) "Dot late" = rider ka naya fix server par available hone se lekar app ke use pehli baar dekhne tak ka time. Push mein ye localhost par aadhe millisecond se kam tha, isliye 0.00 s dikhta hai.
Requests 121 aur 41 isliye hain kyunki polling 0 se 120 second tak, dono end gin ke, hoti hai.

## Kaun se numbers badal sakte hain

Counts (requests, kuch naya nahi, chhute hue fixes) ride aur seed se tay hote hain, isliye har run mein wahi aate hain. Timing wale numbers machine ke saath badalte hain:

- **Dot late (average, worst):** timer ke jitter par depend karta hai. 20x mode mein ek millisecond ka jitter ride ke 20 ms ke barabar gina jaata hai, isliye wahan delays thode zyada aate hain.
- **Bytes:** thode alag aate hain (HTTP headers mein Python ka version likha hota hai, aur timing se fix ka time thoda alag likha jaata hai).
- **Push ka delay:** asli time mein lagbhag 0, 20x mode mein kuch millisecond se lekar ek second ke dasvein hisse tak.

Ek Linux machine par (Python 3.14, 20x, `python3 demo.py`) ek run ke numbers:

| | har 1 s poocho | har 3 s poocho | push |
|---|---|---|---|
| requests / kuch naya nahi / chhute fixes | 121 / 85 / 0 | 41 / 9 / 4 | 1 / 0 / 0 |
| bytes | 33,400 | 11,324 | 2,608 |
| dot late, average / worst | 0.46 s / 1.01 s | 1.33 s / 3.00 s | 0.01 s / 0.10 s |

Matlab idea wahi hai: polling mein zyada poochne par kharcha, kam poochne par delay aur chhute hue fixes; push mein ek connection aur sirf jab rider hile.

## Limits

- Ek rider, ek viewer, localhost. Asli apps mein bahut saare viewers hote hain, mobile network toot-ta hai, battery ki limits hoti hain aur proxies idle connection band kar dete hain. Isliye asli push setup mein reconnect aur ek fallback bhi chahiye.
- Bytes sirf HTTP ke hain: TCP, TLS ya radio ka overhead nahi gina.
- Server-sent events ek taraf ke hain (server se app ki taraf). Browser standard (WHATWG HTML) mein inke baare mein likha hai: "to enable servers to push data to Web pages over HTTP". Isme kisi delivery app ka zikr nahi hai.
- Ride nakli hai: route aur coordinates banaye hue hain.
