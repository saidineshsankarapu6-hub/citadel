#!/bin/sh
# Installs the offline engines into the Ollama server (Linux / Docker).
# Needs internet once; afterwards the engines work offline.
set -e
until ollama list >/dev/null 2>&1; do sleep 2; done
for m in qwen2.5:3b qwen2.5:1.5b qwen2.5vl:3b; do
    ollama pull "$m"
done
ollama create citadel-reasoner -f /local_engine/citadel-reasoner.Modelfile
ollama create citadel-reasoner-lite -f /local_engine/citadel-reasoner-lite.Modelfile
ollama create citadel-vision -f /local_engine/citadel-vision.Modelfile
ollama list
