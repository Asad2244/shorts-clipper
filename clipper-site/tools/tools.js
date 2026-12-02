/* Free creator tools: everything runs in the browser. No data leaves the device. */
(function (g) {
  "use strict";
  var POWER = ["secret","insane","crazy","shocking","unbelievable","epic","ultimate","best","worst","hilarious","funny","viral","wild","brutal",
    "legendary","impossible","genius","mistake","truth","exposed","finally","free","easy","fast","proven","never","nobody","everyone","warning","banned",
    "hidden","mind-blowing","wow","omg","gone wrong","fail","sab se","kamaal","zabardast","pagal","sachai","raaz","hairan","yakeen","dhamaka","khatarnak","mazedaar","kabhi nahi"];
  var CURIOUS = ["why","how","what","wait","secret","nobody","never","finally","vs","wrong","truth","before","after","kyun","kaise","kya","akhir","dekhna","ye dekh"];
  var EMOJI = /\p{Extended_Pictographic}/gu;

  function words(s) { return (s.toLowerCase().match(/[a-z0-9؀-ۿऀ-ॿ']+/g) || []); }
  function hasPhrase(low, p) { return new RegExp("(^|[^a-z])" + p.replace(/[-]/g, "[- ]") + "([^a-z]|$)").test(low); }

  /* ---------- 1) title checker ---------- */
  function scoreTitle(title, keyword) {
    title = (title || "").trim();
    var checks = [], pts = 0, max = 70, low = title.toLowerCase(), len = title.length;
    function add(level, text, p) { checks.push({ level: level, text: text }); pts += p || 0; }

    if (len >= 40 && len <= 60) add("ok", "Length is " + len + " characters: fits fully on most phones (best range 40 to 60).", 25);
    else if ((len >= 30 && len < 40) || (len > 60 && len <= 70)) add("warn", "Length is " + len + " characters. Aim for 40 to 60 so nothing is cut off.", 15);
    else if (len === 0) add("bad", "Type a title first.", 0);
    else if (len < 30) add("warn", "Only " + len + " characters. A bit more detail (40 to 60) usually works better.", 8);
    else add("bad", "Too long (" + len + " characters). Long titles get cut off; shorten to 60 or less.", len <= 80 ? 8 : 0);

    if (/\d/.test(title)) add("ok", "Has a number. Numbers make a title feel concrete.", 10);
    else add("warn", "No number. Something like \"3 mistakes\" or \"in 10 seconds\" can help.", 0);

    var cur = CURIOUS.filter(function (w) { return hasPhrase(low, w); });
    if (/\?/.test(title) || cur.length) add("ok", "Creates curiosity (" + (cur[0] ? "\"" + cur[0] + "\"" : "question mark") + ").", 10);
    else add("warn", "No curiosity hook. Try a question, or words like \"wait\", \"why\", \"nobody\".", 0);

    var pw = POWER.filter(function (w) { return hasPhrase(low, w); });
    if (pw.length >= 2) add("ok", "Strong emotional words: " + pw.slice(0, 3).join(", ") + ".", 15);
    else if (pw.length === 1) add("ok", "One strong word (\"" + pw[0] + "\"). One more could help.", 8);
    else add("warn", "No emotional or power word (like \"insane\", \"funny\", \"secret\").", 0);

    var em = (title.match(EMOJI) || []).length;
    if (em >= 1 && em <= 2) add("ok", "Good emoji use (" + em + ").", 10);
    else if (em > 2) add("warn", "Many emojis (" + em + "). One or two look cleaner.", 3);
    else add("warn", "No emoji. One emoji at the end can raise attention.", 0);

    keyword = (keyword || "").trim().toLowerCase();
    if (keyword) {
      max = 90;
      var pos = low.indexOf(keyword);
      if (pos === -1) add("bad", "Your keyword \"" + keyword + "\" is not in the title.", 0);
      else if (pos <= 40) add("ok", "Keyword appears early in the title.", 20);
      else add("warn", "Keyword is there but late. Move it to the first half.", 10);
    }

    var letters = title.replace(/[^A-Za-z]/g, ""), caps = letters.replace(/[^A-Z]/g, "");
    if (letters.length >= 8 && caps.length / letters.length > 0.5) add("bad", "Mostly CAPITAL LETTERS. It looks spammy and hurts trust.", -15);
    if ((title.match(/!/g) || []).length > 2) add("bad", "Too many exclamation marks.", -10);
    var counts = {}; words(title).forEach(function (w) { if (w.length > 3) counts[w] = (counts[w] || 0) + 1; });
    if (Object.keys(counts).some(function (k) { return counts[k] >= 3; })) add("bad", "A word repeats 3 or more times.", -10);
    if ((title.match(/#/g) || []).length > 3) add("bad", "More than 3 hashtags in the title. Put hashtags in the description.", -10);

    var score = Math.max(0, Math.min(100, Math.round(pts / max * 100)));
    if (!len) score = 0;
    return { score: score, label: score >= 75 ? "Strong" : score >= 50 ? "Decent" : "Needs work", checks: checks, length: len };
  }

  /* ---------- 2) title generator ---------- */
  var T = {
    en: {
      funny: ["{T} Went Horribly Wrong 😂", "I Can't Stop Laughing at This {T} Moment 😂", "{T} But Everything Goes Wrong", "The Funniest {T} Moment You'll See Today 😂",
              "Nobody Expected This in {T} 😂", "{T}: Try Not to Laugh", "This {T} Fail Is Too Good 😂"],
      shock: ["You Won't Believe This {T} Moment 😱", "{T}: The Moment Everyone Is Talking About 🔥", "This {T} Clip Broke the Internet 🤯", "Wait for the End… {T} 😱",
              "The Craziest {T} Moment Ever 🔥", "{T} Just Got Insane 🤯", "Nobody Saw This {T} Twist Coming 😱"],
      curiosity: ["Why {T} Is Going Viral Right Now", "What Happens Next in {T}? 👀", "The Truth About {T} Nobody Tells You", "{N} Things About {T} You Didn't Know",
                  "Is {T} Really Worth It?", "I Finally Understand {T} 🤔", "How {T} Actually Works (In 30 Seconds)"],
      howto: ["How to Do {T} in {N} Easy Steps", "{T} Explained in 30 Seconds ⏱️", "{N} {T} Mistakes to Avoid ❌", "The Easiest Way to {T}",
              "Stop Doing {T} Wrong ❌", "{T} for Beginners (Quick Guide)", "{N} Tips to Get Better at {T} 🔥"],
      story: ["I Tried {T} for 24 Hours and This Happened", "My {T} Story Will Surprise You", "How {T} Changed Everything for Me",
              "This Is What {T} Really Looks Like", "The Day {T} Went Viral", "I Did {T} So You Don't Have To 😅", "{T}: What Nobody Showed You"]
    },
    roman: {
      funny: ["{T} ka sab se funny moment 😂", "{T} mein ye kya ho gaya 😂", "Hasi nahi ruki: {T} 😂", "{T} ka mazedaar scene 😂",
              "Is {T} ne to pagal kar diya 😂", "{T} fail: ye dekh kar hasoge 😂", "Kisi ne socha nahi tha {T} mein ye hoga 😂"],
      shock: ["Ye {T} dekh kar yakeen nahi aayega 😱", "{T} ka sab se khatarnak moment 🔥", "Akhir tak dekhna: {T} 😱", "{T} mein ye kisi ne nahi socha tha 🤯",
              "{T} ne internet hila diya 🔥", "Ye {T} clip viral kyun ho rahi hai 😱", "{T}: dhamaka ho gaya 🔥"],
      curiosity: ["{T} ki asli sachai 👀", "{T} ke baare mein ye raaz koi nahi batata", "{N} baatein {T} ke baare mein jo aap nahi jaante", "Akhir {T} itna viral kyun hai?",
                  "{T} ka raaz kya hai? 🤔", "Ye {T} dekh kar hairan reh jaoge", "Aage kya hua {T} mein? 👀"],
      howto: ["{T} kaise karein: {N} asaan steps", "{T} 30 second mein samjhein ⏱️", "{N} {T} ki ghaltiyan jo sab karte hain ❌", "{T} ka sab se asaan tareeqa",
              "{T} galat mat karo ❌", "{T} beginners ke liye", "{N} tips {T} behtar karne ke liye 🔥"],
      story: ["Maine {T} 24 ghante try kiya, phir ye hua", "Meri {T} ki kahani hairan kar degi", "{T} ne meri zindagi badal di", "Ye hai {T} ki asli haqeeqat",
              "Wo din jab {T} viral hua", "{T} maine kiya taake aap na karein 😅", "{T}: jo kisi ne nahi dikhaya"]
    }
  };
  function mulberry(a) { return function () { a |= 0; a = a + 0x6D2B79F5 | 0; var t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function genTitles(topic, style, lang, count, seed) {
    topic = (topic || "").trim().replace(/\s+/g, " ");
    if (!topic) return [];
    var set = (T[lang] || T.en), pool = [];
    if (style === "all") Object.keys(set).forEach(function (k) { pool = pool.concat(set[k]); }); else pool = (set[style] || set.funny).slice();
    var rnd = mulberry(seed || 1);
    for (var i = pool.length - 1; i > 0; i--) { var j = Math.floor(rnd() * (i + 1)), x = pool[i]; pool[i] = pool[j]; pool[j] = x; }
    var N = [3, 5, 7][Math.floor(rnd() * 3)];
    return pool.slice(0, count || 8).map(function (t) { return t.replace(/\{T\}/g, topic).replace(/\{N\}/g, N); });
  }

  /* ---------- 3) hashtag generator ---------- */
  var NICHE = {
    gaming: ["gaming","gamer","gameplay","gamingclips","gamingcommunity","ps5","pcgaming","funnygaming","gamingmemes","highlights","streamer","clips"],
    funny: ["funny","comedy","memes","lol","humor","funnyvideos","fails","laugh","relatable","jokes","prank","entertainment"],
    education: ["education","learn","knowledge","facts","didyouknow","study","tips","howto","science","history","explained","motivation"],
    vlog: ["vlog","dayinmylife","lifestyle","dailyvlog","creator","contentcreator","story","life","travel","minivlog","routine","relatable"],
    music: ["music","song","cover","singer","newmusic","musician","lyrics","vocals","beats","livemusic","acoustic","trending"],
    sports: ["sports","football","cricket","highlights","goals","fitness","workout","athlete","match","training","skills","gym"],
    tech: ["tech","technology","gadgets","ai","review","unboxing","smartphone","coding","software","apps","innovation","techtips"],
    news: ["news","breaking","update","worldnews","trending","today","politics","explained","facts","headlines","current","viral"],
    food: ["food","recipe","cooking","foodie","streetfood","easyrecipe","yummy","homemade","chef","foodlover","delicious","kitchen"]
  };
  var PLAT = { youtube: ["shorts", "youtubeshorts"], tiktok: ["fyp", "foryou", "foryoupage"], instagram: ["reels", "instagramreels", "explore"] };
  var LANGTAG = { english: [], urdu: ["urdu", "pakistan", "urduvideos"], hindi: ["hindi", "india", "hindivideos"], roman: ["urdu", "hindi", "desi"] };
  var STOP = "the and for with that this from your you are was were have has had not but how why what when into about just like".split(" ");
  function clean(s) { return s.toLowerCase().replace(/[^a-z0-9؀-ۿऀ-ॿ]/g, ""); }
  function genHashtags(o) {
    var phrases = (o.topic || "").split(/[,\n]+/).map(function (s) { return s.trim(); }).filter(Boolean);
    var topic = [];
    phrases.forEach(function (p) {
      var joined = clean(p); if (joined.length >= 3 && joined.length <= 30) topic.push(joined);
      p.split(/\s+/).forEach(function (w) { var c = clean(w); if (c.length >= 4 && STOP.indexOf(c) < 0) topic.push(c); });
    });
    function uniq(a) { var seen = {}; return a.filter(function (x) { if (!x || seen[x]) return false; seen[x] = 1; return true; }); }
    topic = uniq(topic);
    var plat = PLAT[o.platform] || PLAT.youtube, niche = NICHE[o.niche] || [], lang = LANGTAG[o.lang] || [];
    var rec = uniq([].concat(topic.slice(0, 2), plat.slice(0, 1), niche.slice(0, 1), lang.slice(0, 1), topic.slice(2, 3), niche.slice(1, 2))).slice(0, 5);
    var all = uniq([].concat(topic, plat, niche, lang)).slice(0, o.platform === "youtube" ? 15 : 20);
    function h(a) { return a.map(function (x) { return "#" + x; }); }
    return { recommended: h(rec), all: h(all) };
  }

  /* ---------- helpers ---------- */
  function toast(msg) {
    var t = document.getElementById("toast"); if (!t) { t = document.createElement("div"); t.id = "toast"; t.className = "toast"; document.body.appendChild(t); }
    t.textContent = msg; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(function () { t.classList.remove("on"); }, 1400);
  }
  function copy(text) {
    function done() { toast("Copied"); }
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(done, fallback); } else fallback();
    function fallback() { var a = document.createElement("textarea"); a.value = text; a.style.position = "fixed"; a.style.opacity = "0"; document.body.appendChild(a); a.select();
      try { document.execCommand("copy"); done(); } catch (e) { toast("Press Ctrl+C to copy"); } document.body.removeChild(a); }
  }
  g.ST = { scoreTitle: scoreTitle, genTitles: genTitles, genHashtags: genHashtags, copy: copy, toast: toast };
})(window);
