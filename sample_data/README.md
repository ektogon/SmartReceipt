# Sample data

This folder contains **synthetic, anonymised** data for local experiments. No
real receipts or personal data are included.

| File | Purpose |
| --- | --- |
| `sample_receipt.txt` | OCR text of a fictional Russian receipt used by parser tests and the OCR notebook. |
| `generate_sample_receipt.py` | Draws `sample_receipt.png` from the text file with Pillow (no internet required). |

## Generate a sample image

```powershell
.venv\Scripts\python.exe sample_data\generate_sample_receipt.py
```

The script writes `sample_data/sample_receipt.png`. Upload it to the
"Добавить чек" page. With a real PaddleOCR backend the text will be
recognised; with `OCR_BACKEND=mock` the API returns a fixed demo receipt for
tests and UI demonstrations only.

## Disclaimer

The store name, INN, address and amounts are fictional. Do not commit real
receipt photos to the repository.
