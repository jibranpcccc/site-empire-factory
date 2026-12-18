import json
import os
import re
import urllib.parse

FACTORY_DIR = os.path.dirname(os.path.abspath(__file__))
TRACKER_CONFIG_PATH = os.path.join(FACTORY_DIR, "tracker_config.json")
DEFAULT_TRACKER_URL = "https://empire-pulse-stats.netlify.app"
MARKER_START = "<!-- EMPIRE-OWN-TRACKER -->"
MARKER_END = "<!-- /EMPIRE-OWN-TRACKER -->"
MARKER_RE = re.compile(r"\s*<!-- EMPIRE-OWN-TRACKER -->.*?<!-- /EMPIRE-OWN-TRACKER -->", re.DOTALL)


def get_tracker_url():
    if os.path.exists(TRACKER_CONFIG_PATH):
        try:
            with open(TRACKER_CONFIG_PATH, "r", encoding="utf-8") as f:
                url = str(json.load(f).get("tracker_url", "")).strip().rstrip("/")
                if url:
                    return url
        except Exception:
            pass
    return DEFAULT_TRACKER_URL


def get_tracker_snippet(slug, live_url=""):
    tracker_url = get_tracker_url()
    if not tracker_url or not slug:
        return ""
    safe_slug = re.sub(r"[^a-z0-9_-]", "", str(slug).strip().lower())
    host = urllib.parse.urlparse(live_url or "").netloc or ""
    ep_hit = f"{tracker_url}/api/hit"
    ep_px = f"{tracker_url}/api/pixel?s={urllib.parse.quote(safe_slug)}&h={urllib.parse.quote(host)}&p=/"

    return f"""    {MARKER_START}
    <script>
      (function(){{
        var ep={json.dumps(ep_hit)},sl={json.dumps(safe_slug)};
        function send(ev,tgt){{
          try{{
            var qs=new URLSearchParams(location.search);
            var d={{s:sl,h:location.hostname,p:location.pathname,r:document.referrer||'',u:qs.get('utm_source')||'',e:ev,t:tgt||''}};
            var body=JSON.stringify(d);
            if(navigator.sendBeacon){{navigator.sendBeacon(ep,new Blob([body],{{type:'text/plain'}}));}}
            else{{fetch(ep,{{method:'POST',mode:'cors',keepalive:true,headers:{{'Content-Type':'text/plain'}},body:body}}).catch(function(){{}});}}
          }}catch(e){{}}
        }}
        send('view','');
        document.addEventListener('click',function(ev){{
          var el=ev.target&&ev.target.closest?ev.target.closest('a[href^="http"],.copy-btn,.btn-copy-invite'):null;
          if(!el)return;
          if(el.tagName==='A'){{
            try{{var u=new URL(el.href);if(u.hostname&&u.hostname!==location.hostname)send('click',el.href.slice(0,200));}}catch(e){{}}
          }}else{{
            var oc=el.getAttribute('onclick')||'';
            var m=oc.match(/https?:\\/\\/[^'"\\s)]+/);
            var tgt=el.getAttribute('data-url')||(m?m[0]:'')||(el.textContent||'').trim();
            send('click','copy:'+tgt.slice(0,120));
          }}
        }},true);
      }})();
    </script>
    <noscript><img src="{ep_px}" width="1" height="1" alt="" style="position:absolute;opacity:0;pointer-events:none"></noscript>
    {MARKER_END}"""


def inject_tracker_into_html(html_text, slug, live_url=""):
    snippet = get_tracker_snippet(slug, live_url)
    if not snippet:
        return html_text
    cleaned = MARKER_RE.sub("", html_text)
    if "</head>" in cleaned:
        return cleaned.replace("</head>", f"{snippet}\n</head>", 1)
    if "</body>" in cleaned:
        return cleaned.replace("</body>", f"{snippet}\n</body>", 1)
    return cleaned + "\n" + snippet
