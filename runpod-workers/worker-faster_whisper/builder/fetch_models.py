from model_pins import MODELS, model_path

for model_name in MODELS:
    print(f"Downloading {model_name}...")
    model_path(model_name, local_files_only=False)
    print(f"Finished downloading {model_name}.")

print("Finished downloading all models.")
