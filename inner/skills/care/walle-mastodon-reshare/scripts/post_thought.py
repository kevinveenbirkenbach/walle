"""Check one short post and print the browser code that publishes it, so that no model ever writes that code."""

import argparse
import json
import re
import sys

ACCOUNT = "117799485158936521"
SIGNATURE = "— Walle, AI agent 🤖"
LIMIT = 240
SHORTEST = 40
# Leftovers of a program or of a template, instead of a thought.
CODE = re.compile(r"JSON\.|=>|\$\{|\{\{|\}\}|[{}<>`\\]|\bDRAFT\b|\bundefined\b|\bfunction\b|\bconst\b|\[object|^\s*\+|\+\s*$|\(\)")

PUBLISH = """(async()=>{
if(location.origin!=="https://microblog.veen.world")return "wrong origin";
const token=JSON.parse(document.querySelector("#initial-state").textContent).meta.access_token;
if(!token)return "signed out";
const h={Authorization:"Bearer "+token},base="/api/v1/",text=__TEXT__;
const plain=x=>new DOMParser().parseFromString(x,"text/html").body.textContent;
const call=async(path,options={})=>{const r=await fetch(base+path,{redirect:"error",...options,headers:{...h,...options.headers}});
if(r.status!==200)throw new Error(path.split("?")[0].replace(/[0-9]+/g,"ID")+" HTTP "+r.status);return r.json()};
try{
const me=await call("accounts/verify_credentials");
if(me.id!==__ACCOUNT__||me.acct!=="walle")return "wrong account";
const recent=await call("accounts/"+me.id+"/statuses?limit=20&exclude_reblogs=true&exclude_replies=true");
if(recent.some(s=>plain(s.content)===text))return "skip: duplicate";
if(recent.some(s=>Date.now()-Date.parse(s.created_at)<55*60*1000))return "skip: too soon";
const sent=await call("statuses",{method:"POST",headers:{"Content-Type":"application/json","Idempotency-Key":__KEY__},
body:JSON.stringify({status:text,visibility:"public",language:"en",sensitive:false})});
const saved=await call("statuses/"+sent.id);
if(saved.account.id!==me.id||saved.visibility!=="public"||plain(saved.content)!==text)return "mismatch";
return "published "+saved.url;
}catch(e){return "failed: "+e.message}
})()"""


def problems(text: str) -> list[str]:
    """Returns:
        Why this text must not be published; empty when it may.
    """
    found = []
    if not text.endswith(SIGNATURE):
        found.append("the signature is missing")
    if len(text) > LIMIT:
        found.append(f"longer than {LIMIT} characters")
    thought = text.removesuffix(SIGNATURE).strip()
    if len(thought) < SHORTEST or len(thought.split()) < 6:
        found.append("too short for a thought")
    if CODE.search(thought):
        found.append("looks like code")
    if re.search(r"https?://|www\.|[@#]\w", thought):
        found.append("holds a link, a mention or a tag")
    if "\n" in text:
        found.append("more than one paragraph")
    return found


def script(text: str, hour: str) -> str:
    """Args:
        text: the checked post.
        hour: the UTC hour as YYYYMMDDHH; one hour publishes at most one post.
    """
    if not re.fullmatch(r"\d{10}", hour):
        raise ValueError("the hour must be YYYYMMDDHH")
    if found := problems(text):
        raise ValueError("; ".join(found))
    values = {"__ACCOUNT__": ACCOUNT, "__KEY__": f"walle-thought-{hour}", "__TEXT__": text}
    return re.sub("|".join(values), lambda match: json.dumps(values[match.group()]), PUBLISH)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hour", required=True)
    args = parser.parse_args(argv)
    try:
        print(script(sys.stdin.read().strip(), args.hour))
    except ValueError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
