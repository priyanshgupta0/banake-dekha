# Ep 2: TICK, ek chhota chat server

Message ke aage 1 tick, phir 2 ticks, phir blue tick kaise aata hai? Ye demo wahi dikhata hai: **receiver offline ho toh bhi server message
rakh leta hai, aur wapas aane par hi deliver karta hai. Retry mein same message id ho toh dusri row nahi banti. Server ke paas queue na ho
toh message kho jaata hai.**

Ek toy chat server hai, ek SQLite file, sirf localhost par. Koi encryption nahi, koi asli users nahi.

> Ye WhatsApp ya kisi bhi asli app ka code nahi hai. Ye seekhne ke liye ek chhota demo hai; asli chat systems isse kahin zyada karte hain.

## Kya hai folder mein

| File | Kya karti hai |
|------|---------------|
| `chat.py` | Chhota HTTP server (`ThreadingHTTPServer` + SQLite). Message ki state: `sent` -> `delivered` -> `read`. `POST /send` message rakhta hai, `GET /inbox` receiver ko uske waiting messages deta hai, `POST /read` blue karta hai, `GET /status` state aur teeno times batata hai. `client_id` aaye toh retry safe hota hai. `QUEUE=False` wala "no line" version bhi isi mein hai. |
| `demo.py` | Server ko thread mein chalata hai aur teen scenarios chalata hai. Apne claims `assert` bhi karta hai. |
| `terminal.txt` | Ek sample run ka output (Linux par chala). |
| `results.json` | Usi run ke saare numbers. |

## Kaise chalayein

Sirf Python 3.9+ chahiye, koi pip install nahi (standard library only).

```sh
cd ep2-tick
python3 demo.py
```

Port `8702` khali hona chahiye. Lagbhag 7 second lagte hain. Chalne par `terminal.txt` aur `results.json` dobara likhi jaati hain.

## Kya dikhega

Teen runs, alice bob ko message bhejti hai:

1. **Store and forward:** bob 4 second offline hai. Alice do message bhejti hai; message 2 ka ack kho jaata hai (client mein simulate kiya hai),
   toh wo same `client_id` se retry karti hai. Server ke paas **2 messages waiting** (abhi tak `sent`). Bob wapas aata hai, dono
   **delivered**, phir chat kholne par dono **read**. Order wahi rehta hai, retry se **rows 2 hi** rehti hain.
2. **No line (`QUEUE=False`):** bob offline hai, server kuch rakhta nahi. Bob ko **0 messages** milte hain, **1 message lost**.
3. **Retry bina `client_id` ke:** server pehchaan nahi paata ki ye retry hai, **2 rows** ban jaati hain (bob ko do baar dikhta).

## Sent / delivered / read (5 lines)

1. **Sent (1 tick):** server ne message apne paas save kar liya. Isse zyada kuch nahi pata ki bob tak pahuncha ya nahi.
2. **Delivered (2 ticks):** bob ke phone ne server se apne messages le liye. Ye tabhi hota hai jab bob online aata hai.
3. **Read (blue):** bob ne chat khol li aur uske phone ne server ko bataya; server state `read` kar deta hai.
4. Bob offline ho toh message kahin jaata nahi; server use `sent` state mein rakhta hai jab tak bob wapas na aaye.
5. Isliye server ko message tab tak sambhalke rakhna padta hai jab tak receiver wapas na aaye. Warna Run 2 jaisa message kho jaata hai.

## Limits

- Bob ko khud `/inbox` poll karna padta hai aur alice `/status` poll karti hai; asli app push karta hai (wo alag topic hai).
- Ek process, ek database file, offline hona ek fixed `sleep` hai.
- `QUEUE=False` mein "bob online hai" ka matlab hai "pichle 1 second mein `/inbox` call hua".
- Teeno status naam (`sent`, `delivered`, `read`) Meta ke public WhatsApp Business Platform status webhook reference mein bhi hain:
  https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/status
  Wo page ye nahi batata ki app andar se kaise bana hai.
