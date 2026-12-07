# Banake Dekha

Small real builds behind everyday products. Har episode mein ek chhoti si cheez khud banake dekhte hain, taaki samajh aaye
ki roz ke apps ke peeche kya chal raha hota hai. Hinglish reel series by [@builtbypriyansh](https://www.instagram.com/builtbypriyansh/) on Instagram.

Code chhota rakha hai, standard library jahan ho sake, aur har demo ek command se chalta hai.

## Episodes

| Ep | Folder | Topic |
|----|--------|-------|
| 1 | [ep1-paisa](ep1-paisa/) | Same payment do baar bheji: bina idempotency key ke do baar katta hai, key ke saath ek baar |
| 2 | [ep2-tick](ep2-tick/) | Message ke ticks: receiver offline ho toh server message rakhta hai, retry mein dusri row nahi banti, queue na ho toh message kho jaata hai |
| 3 | [ep3-tatkal](ep3-tatkal/) | 10 seats, 100 log ek saath: bina lock ke 10 seats ke liye lagbhag 100 tickets bik jaate hain, lock se exactly 10, aur waiting line se zyadatar ko "abhi ruko" (429) |
| 4 | [ep4-rider](ep4-rider/) | Rider ka dot: har 1 s poochne par 121 requests (85 mein kuch naya nahi), har 3 s par 41 requests aur 4 locations chhut gayi, push mein 1 connection aur sirf jab rider hile |
| 5 | [ep5-scroll](ep5-scroll/) | Infinite scroll, 10 lakh posts: page 50,000 par OFFSET ko 11.6 ms lagte hain, cursor ko 0.013 ms; page 1 par dono barabar; par cursor seedha kisi page par nahi kood sakta |

Aur episodes aa rahe hain.

## License

MIT, see [LICENSE](LICENSE).
