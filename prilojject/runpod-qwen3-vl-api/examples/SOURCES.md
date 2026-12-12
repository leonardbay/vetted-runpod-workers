# Example image sources

The smoke / Hub test archive `examples/datasets/tiny_docs.zip` contains 2–3 small images used only to check that OCR / VQA returns non-empty text. None of them are commercial stock, celebrity photos, or the official Alibaba Qwen `demo.jpeg` / `receipt.png` CDN assets.

| File in the zip | Origin | License / notes |
|---|---|---|
| `sign_hello_world.png` | Generated for this repository (a green sign that reads **HELLO WORLD** / **Qwen3-VL API SMOKE**) | Original work of this project; you may treat it as CC0 / public domain |
| `shipping_manifest.png` | Generated for this repository (a one-page form with **SHIPPING MANIFEST** and **TRACKING ID: AB-1947**) | Original work of this project; you may treat it as CC0 / public domain |
| `earth_apollo17.jpg` | NASA image `as17-148-22727` — *The Blue Marble*, Earth photographed by the Apollo 17 crew on 7 December 1972. Downloaded from the NASA Image and Video Library small derivative and resized for the smoke archive. | NASA media generally is in the public domain. Catalog: https://images.nasa.gov/details/as17-148-22727 — source: https://images-assets.nasa.gov/image/as17-148-22727/as17-148-22727~small.jpg |

Success criteria for the OCR smoke: every file yields a non-empty answer. For `sign_hello_world.png` the text **HELLO WORLD** should be recognizable; for `shipping_manifest.png`, **SHIPPING MANIFEST** and/or **AB-1947** should be recognizable. The Earth photo is a VQA/description sanity check (a non-empty description of a planet / Earth is enough).
