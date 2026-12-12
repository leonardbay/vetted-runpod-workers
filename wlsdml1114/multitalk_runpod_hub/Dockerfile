# Use the base image that has necessary CUDA and Python environments
FROM wlsdml1114/multitalk-base:1.3@sha256:cd55164dd6c6c607c84955b6e7c22f0ef9a15a70a2720bceef16eb1569e1df92 as runtime

WORKDIR /

# Copy all necessary files from your project folder into the container.
# This includes the modified entrypoint.sh, handler.py, and any other required files.
COPY . .

RUN chmod +x ./entrypoint.sh

# Set the entrypoint script to run when the container starts.
# All setup tasks are now handled within this script.
ENTRYPOINT ["./entrypoint.sh"]