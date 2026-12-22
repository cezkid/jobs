#!/bin/bash
# Measurement A (Windows): version pin + gallery install over a local vsix.
# usage: 6-gallery-pin.sh <short scratch dir, e.g. /c/jfv> <script dir>
D=$1; SP=$2; rm -rf "$D"; mkdir -p "$D/data/User/globalStorage" "$D/data/User/profiles/cezjf"; cd "$D"
cat > data/User/globalStorage/storage.json <<'J'
{"userDataProfiles":[{"location":"cezjf","name":"CEZ Job Finder","icon":"briefcase"}]}
J
P="CEZ Job Finder"; L=data/User/profiles/cezjf/extensions.json
C() { code --user-data-dir "$D/data" --extensions-dir "$D/ext" --profile "$P" "$@" 2>&1 | grep -v -e DEP0169 -e trace-dep; }
t0() { python3 -c 'import time;print(time.time())'; }
dt() { python3 -c "import time;print(round(time.time()-$1,1))"; }
entry() { python3 - "$L" "$1" <<'Y'
import json,sys
for e in json.load(open(sys.argv[1])):
    if e["identifier"]["id"].lower()==sys.argv[2]:
        m=e.get("metadata",{}); print(json.dumps({"id":e["identifier"]["id"],"version":e["version"],"pinned":m.get("pinned"),"source":m.get("source"),"isMachineScoped":m.get("isMachineScoped"),"hasUuid":"uuid" in e["identifier"] or "id" in m,"metadataKeys":sorted(m)}))
Y
}
echo "# 6: gallery pin + install over vsix, VS Code $(code --version|head -1), $(uname -s) $(cmd //c ver 2>/dev/null | tr -d '\r'), $(date -u +%FT%TZ)"
echo "## A1: install redhat.vscode-yaml@1.14.0"
s=$(t0); C --install-extension redhat.vscode-yaml@1.14.0; echo "secs=$(dt $s)"; entry redhat.vscode-yaml
echo "## A1b: list + install newest (no version) over the pinned one, no --force"
C --list-extensions --show-versions | grep yaml
C --install-extension redhat.vscode-yaml; entry redhat.vscode-yaml
echo "## A1c: install @1.14.0 again after newest, no --force"
C --install-extension redhat.vscode-yaml@1.14.0; entry redhat.vscode-yaml
echo "## A2: vsix tomoki1207.pdf 0.0.1 (stand-in), mark machine scoped, then --install-extension tomoki1207.pdf --force"
python3 "$SP/mkvsix-id.py" "$D/pdf.vsix" tomoki1207 pdf 0.0.1
C --install-extension "$D/pdf.vsix"; echo "-- after vsix:"; entry tomoki1207.pdf
python3 - "$L" tomoki1207.pdf <<'Y'
import json,sys
p=sys.argv[1]; es=json.load(open(p))
for e in es:
    if e["identifier"]["id"].lower()==sys.argv[2]: e["metadata"]={**e.get("metadata",{}),"isMachineScoped":True}
json.dump(es,open(p,"w"))
Y
echo "-- after mark:"; entry tomoki1207.pdf
s=$(t0); C --install-extension tomoki1207.pdf --force; echo "secs=$(dt $s)"; echo "-- after --force:"; entry tomoki1207.pdf
C --list-extensions --show-versions | grep pdf; ls ext | grep pdf
echo "## A3: wall time, newest already installed"
for i in 1 2 3; do s=$(t0); C --install-extension tomoki1207.pdf --force >/dev/null; echo "--force run $i secs=$(dt $s)"; done
for i in 1 2; do s=$(t0); C --install-extension tomoki1207.pdf >/dev/null; echo "no-force run $i secs=$(dt $s)"; done
echo "-- final:"; entry tomoki1207.pdf
