# Runpod Hub always builds from a Dockerfile. This thin file lets the Hub
# reuse the already-built public image instead of compiling the worker again.
# The real build recipe lives in the repository-root Dockerfile.
#
# Pin the digest (not a floating :latest). Releases of this repo must still
# use targetCommitish=main — this digest is the image pin, not the git target.
FROM ghcr.io/prilojject/runpod-tabbyapi@sha256:0bb3128bcd9b5eb7f0ae2b20ecc3497318dc0bdf96e41c5631d4153be0a37f54
