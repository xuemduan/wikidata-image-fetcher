# wikidata-image-fetcher

Download the P18 image files of Wikidata entities from Wikimedia Commons through the
MediaWiki API, honoring rate limits (`Retry-After` / backoff).

## Usage

```bash
python3 fetch_images.py --qids qids.txt --out images/
```

`qids.txt` holds one Wikidata QID per line. Set `CONTACT` in `fetch_images.py` to your
own address (Wikimedia User-Agent policy). Python 3, standard library only.

## License

MIT
