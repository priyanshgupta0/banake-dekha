# Ep 1: PAISA, ek chhota wallet server

"Pay" button do baar dab gaya, toh paisa do baar kata? Ye demo wahi problem dikhata hai: **same payment request do baar bhejo,
toh bina idempotency key ke paisa do baar katta hai, key ke saath sirf ek baar.**

Ek toy wallet server hai, ek SQLite file, sirf localhost par. Koi asli paisa nahi, koi users nahi, koi security nahi.

> Ye UPI, NPCI ya kisi bhi asli app ka code nahi hai. Ye seekhne ke liye ek chhota demo hai; asli payment systems isse kahin zyada karte hain.

## Kya hai folder mein

| File | Kya karti hai |
|------|---------------|
| `wallet.py` | Chhota HTTP server. `POST /pay` par alice se shop ko paisa bhejta hai, ek SQLite transaction mein. Paisa move hone ke baad reply 1.5 second late bhejta hai (slow reply). `Idempotency-Key` header aaye toh pehle key dhundta hai. |
| `demo.py` | Server ko thread mein chalata hai aur 300 ka payment chaar tarah se bhejta hai. Apne claims `assert` bhi karta hai. |
| `terminal.txt` | Ek sample run ka output (Linux par chala). |
| `results.json` | Usi run ke saare numbers. |

## Kaise chalayein

Sirf Python 3.9+ chahiye, koi pip install nahi (standard library only).

```sh
cd ep1-paisa
python3 demo.py
```

Port `8701` khali hona chahiye. Lagbhag 9.5 second lagte hain. Chalne par `terminal.txt` aur `results.json` dobara likhi jaati hain.

## Kya dikhega

Chaar runs, har ek mein alice ke paas 1000 se shuru hota hai aur payment 300 ka hai:

1. **Bina key:** pehli request 0.5 s mein timeout ho jaati hai (server ne paisa kaat diya, par reply late hai). Client retry karta hai.
   Server ko lagta hai nayi request hai. Ledger mein **2 rows**, balance **1000 -> 400**.
2. **Key ke saath:** wahi flow, par retry mein same key. Server saved answer wapas deta hai (`X-Replayed: true`).
   Ledger mein **1 row**, balance **1000 -> 700**.
3. **Double tap:** same key ki do requests ek hi pal mein. Ledger mein **1 row**.
4. **Same key, alag amount:** reject, **422**.

## Idempotency key ka idea (5 lines)

1. Client har payment ke liye ek unique key banata hai (jaise UUID) aur header mein bhejta hai.
2. Server pehle dekhta hai: ye key pehle aayi thi?
3. Nayi key: paisa move karo aur key ke saath jawab save karo, dono ek hi transaction mein.
4. Purani key, same request: paisa dobara mat hilao, saved jawab wapas bhejo. Retry safe ho jaata hai.
5. Purani key, alag request: galti hai, 422 se mana kar do.

## Limits

- Saved answers ki table hamesha badhti rehti hai; asli system mein expiry chahiye.
- Ek process, ek database file, slow reply ek fixed `sleep` hai.
- Ye pattern public API docs mein bhi hai, jaise Stripe ka "Idempotent requests": https://docs.stripe.com/api/idempotent_requests
