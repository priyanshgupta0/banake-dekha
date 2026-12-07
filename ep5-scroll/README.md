# Ep 5: SCROLL, ek chhota feed jo 10 lakh posts par chalta hai

Ek SQLite table mein 10 lakh (1,000,000) simple posts hain. Feed sabse nayi post pehle dikhata hai, ek page mein 20 posts. Agla page do tareeke se maangte hain aur har page ka time napte hain.
**Page 1 par dono barabar hain (0.010 ms aur 0.011 ms). Par aakhri page, 50,000, par OFFSET ko 11.6 ms lagte hain aur cursor ko 0.013 ms, yaani lagbhag 889 guna fark. OFFSET jitna neeche jaao utna dheema hota hai; cursor har page par ek jaisa rehta hai.**

Ek toy version hai: ek computer, ek SQLite file, cache garam, numbered posts, koi ranking nahi, koi network nahi.

> Ye Instagram ya kisi bhi asli app ka feed code nahi hai. Humein nahi pata unka feed kaise bana hai. Ye seekhne ke liye ek chhota demo hai; asli feed isse kahin zyada karta hai.

## Kya hai folder mein

| File | Kya karti hai |
|------|---------------|
| `make_data.py` | Table `posts(id, user_id, created_at, caption)` banata hai, ek recursive query se 10 lakh rows (har baar wahi rows), aur index `idx_feed ON posts(created_at DESC, id DESC)`. Akela bhi chal sakta hai: `python3 make_data.py` ya `python3 make_data.py --rows 100000`. |
| `demo.py` | Pehle database banata hai (`data/feed.db`, lagbhag 84 MB), phir page 1, 1,000, 5,000, 25,000 aur 50,000 (aakhri page) dono tareeke se napta hai: 3 warm-up run, phir 30 napne wale run, `time.perf_counter()` se, median aur sabse tez dono. Apne claims `assert` jaise checks se bhi parakhta hai (neeche). |
| `terminal.txt` | Episode wale run (7 Dec 2026, Mac par) ka output. |
| `results.json` | Usi run ke saare numbers. |

## Kaise chalayein

Sirf Python 3.9+ chahiye, koi pip install nahi (standard library only).

Poora run, 10 lakh posts, lagbhag 10 second:

```sh
cd ep5-scroll
python3 demo.py
```

Jaldi check ke liye, 1 lakh posts, kuch second mein:

```sh
python3 demo.py --quick
```

`--quick` mode `terminal_quick.txt` aur `results_quick.json` likhta hai. Poora run `terminal.txt` aur `results.json` dobara likh deta hai (toh episode wale numbers dobara dekhne hain toh git se purani file wapas le lo). `data/` folder baad mein delete kar sakte ho; agle run mein dobara ban jaata hai.

## Do tareeke

- **OFFSET:** `... ORDER BY created_at DESC, id DESC LIMIT 20 OFFSET 999980`. "Itni posts chhodo, phir 20 do." Database seedha 999,981 vi post par kood nahi sakta; wo index mein har chhodi hui post ke upar se ek ek karke guzarta hai. Isliye shuru ke pages tez aur gehre pages dheere.
- **Cursor (keyset pagination):** `... WHERE (created_at, id) < (?, ?) ORDER BY created_at DESC, id DESC LIMIT 20`. App aakhri dikhayi gayi post ka `(created_at, id)` yaad rakhta hai (yahi cursor hai) aur uske baad ki 20 posts maangta hai. Index seedha usi post par pahunchta hai, toh har page ka kharcha ek jaisa. `id` tie-break ke liye hai: do posts ka time ek hi ho sakta hai, aur id ke bina kuch posts chhut jaayengi ya do baar dikhengi.

Dono ek hi index `idx_feed` use karte hain. SQLite ka `EXPLAIN QUERY PLAN` bhi yahi dikhata hai: OFFSET `SCAN posts USING INDEX idx_feed`, cursor `SEARCH posts USING INDEX idx_feed (created_at<?)`.

## Kya dikhega

Median of 30 runs, milliseconds, ek page = 20 posts (`terminal.txt`, 7 Dec 2026, Mac par, Python 3.9.6, SQLite 3.54.0):

| page | OFFSET kitni posts chhodta hai | OFFSET | cursor |
|---|---|---|---|
| 1 | 0 | 0.010 | 0.011 |
| 1,000 | 19,980 | 0.201 | 0.013 |
| 5,000 | 99,980 | 0.999 | 0.013 |
| 25,000 | 499,980 | 5.7 | 0.012 |
| 50,000 (aakhri) | 999,980 | 11.6 | 0.013 |

Aakhri page par OFFSET ne cursor se 889 guna zyada time liya (11.6 ms vs 0.013 ms). Page 1 par dono barabar hain; fark sirf neeche jaakar aata hai.
`demo.py` ye checks bhi chalata hai, aur koi fail ho toh non-zero exit deta hai: dono tareeke wahi posts lautate hain; gehra page page 1 se dheema (OFFSET); gehre page par OFFSET cursor se 3 guna se zyada; cursor ka gehra page apne page 1 se 3 guna se kam; cursor naye posts par kuch repeat nahi karta; aur check ke baad database waisa ka waisa.

## Kaun se numbers badal sakte hain

Posts, pages aur queries wahi rehte hain; timing machine ke saath badalti hai. Shape wahi rehta hai: OFFSET page number ke saath badhta hai, cursor flat rehta hai. Ek Linux machine par (Python 3.14.4, SQLite 3.46.1, `python3 demo.py`) ek run:

| page | OFFSET | cursor |
|---|---|---|
| 1 | 0.038 | 0.034 |
| 25,000 | 25.6 | 0.036 |
| 50,000 | 52.0 | 0.036 |

Yahan sab kuch Mac se dheema aaya, par OFFSET ka gehra page tab bhi cursor se kai sau guna dheema (1443x) aur cursor tab bhi flat. Ye chhote numbers isliye hain kyunki poori 84 MB file memory mein hai aur machine tez hai; asli system mein data disk se aata hai aur numbers alag honge.

## Limits

- **Cursor seedha page N par nahi kood sakta.** Use bas itna pata hai ki "is post ke baad". Cursor se page 50,000 dikhana ho toh pehle ke 50,000 pages ek ek karke chalne padte hain: 50,000 queries, is run mein lagbhag 678 ms, jabki OFFSET ki ek query 11.6 ms mein ho jaati hai. Jo feed sirf aage scroll hota hai use jump nahi chahiye; numbered pages (1, 2, 3 ... 50,000) ko chahiye.
- **Naye posts beech mein aaye toh:** OFFSET mein sab neeche khisak jaata hai, isliye page 25,000 dikhane ke baad 3 nayi posts aayi toh agle page par 3 posts dobara dikhi; cursor mein 0. (Ye check ek transaction ke andar hota hai jo rollback ho jaati hai.)
- Ek SQLite file, ek reader, warm cache, koi ranking nahi, koi network nahi. Asli system mein bahut saare servers aur users hote hain, aur feed sirf "sabse nayi pehle" nahi hota.
- Posts numbered hain (`caption number 1 about nothing in particular`); asli posts, users ya ranking nahi.
