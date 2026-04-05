//Latitude: 51.31543, Longitude: -0.75167, GU16 7PL, ID in LocationEntities=LocationEntityId in KioskEntities = 467, ID in Kioskentities = KioskEntityId in Transactions =226
//npm init -y
//node leadsearch1.js --lat=51.31543 --lon=-0.75167
//

const axios = require("axios");

const APIFY_TOKEN = ""; //nostalgic_dumpling

// Extract username from URL
function getInstagramUsername(url) {
  try {
    const clean = url.split("?")[0].replace(/\/$/, "");
    return clean.split("/").pop();
  } catch {
    return null;
  }
}

// APIFY INSTAGRAM FOLLOWERS
async function getInstagramFollowersApify(url) {
  if (!url) return 0;

  const username = getInstagramUsername(url);
  if (!username) return 0;

  try {
    const response = await axios.post(
      `https://api.apify.com/v2/acts/apify~instagram-profile-scraper/run-sync-get-dataset-items?token=${APIFY_TOKEN}`,
      {
        usernames: [username]
      },
      { timeout: 20000 }
    );

    const data = response.data;

    if (data && data.length > 0) {
      return data[0].followersCount || 0;
    }

    return 0;
  } catch (err) {
    console.log("Apify IG error:", username);
    return 0;
  }
}

const puppeteer = require("puppeteer");
const fs = require("fs");

//const OVERPASS_URL = "https://overpass-api.de/api/interpreter";
const OVERPASS_URL = "https://overpass.kumi.systems/api/interpreter";


// ---------------- FETCH DATA ----------------
async function fetchCleaningBusinesses(lat, lon, radiusKm) {
  const query = `
    [out:json][timeout:10];
    (
      node["craft"="cleaning"](around:${radiusKm * 1000},${lat},${lon});
      node["shop"="cleaning"](around:${radiusKm * 1000},${lat},${lon});
    );
    out body;
  `;

  const res = await fetch(OVERPASS_URL, {
    method: "POST",
    body: query,
    headers: { "Content-Type": "text/plain" }
  });

  const text = await res.text();

  if (!text.startsWith("{")) {
    console.error("Overpass returned non-JSON:", text.slice(0, 500));
    throw new Error("Invalid response from Overpass");
  }

  const data = JSON.parse(text);
  return data.elements;
}

// ---------------- SCRAPE SOCIALS ----------------
async function extractSocialsFromWebsite(url) {
  if (!url) return {};
  try {
    const res = await fetch(url);
    const html = await res.text();
    return {
      facebook: (html.match(/facebook\.com\/[^\s"'<>]+/) || [])[0] || "",
      instagram: (html.match(/instagram\.com\/[^\s"'<>]+/) || [])[0] || "",
      twitter: (html.match(/twitter\.com\/[^\s"'<>]+/) || [])[0] || "",
      linkedin: (html.match(/linkedin\.com\/[^\s"'<>]+/) || [])[0] || "",
    };
  } catch {
    return {};
  }
}

async function findInstagramFromName(name) {
  if (!name) return "";

  try {
    const query = `${name} instagram`;

    const response = await axios.post(
      `https://api.apify.com/v2/acts/apify~google-search-scraper/run-sync-get-dataset-items?token=${APIFY_TOKEN}`,
      {
        queries: [query],
        maxPagesPerQuery: 1
      },
      { timeout: 20000 }
    );

    const results = response.data;

    for (const r of results) {
      if (r.url && r.url.includes("instagram.com")) {
        return r.url;
      }
    }

    return "";
  } catch (err) {
    console.log("Google search error:", name);
    return "";
  }
}

//--------followers count---

async function getInstagramFollowers(page, url) {
  if (!url) return 0;

  try {
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 15000 });

    const content = await page.content();

    const match = content.match(/"edge_followed_by":{"count":(\d+)}/);

    if (match) return parseInt(match[1]);
    return 0;

  } catch {
    return 0;
  }
}

//------try facebook// NEW: APIFY FACEBOOK FOLLOWERS
async function getFacebookFollowersApify(url) {
  if (!url) return 0;

  try {
    // We use the Facebook Page Scraper actor
    // This handles the complex rendering and bot detection
    const response = await axios.post(
      `https://api.apify.com/v2/acts/apify~facebook-page-scraper/run-sync-get-dataset-items?token=${APIFY_TOKEN}`,
      {
        urls: [{ "url": url }],
        maxPosts: 0, // We only want the page info, not the posts (saves time/money)
      },
      { timeout: 30000 }
    );

    const data = response.data;

    if (data && data.length > 0) {
      // The scraper usually returns 'followers', but we'll check common field names
      return data[0].followers || data[0].likes || 0;
    }

    return 0;
  } catch (err) {
    console.log("Apify FB error for URL:", url);
    return 0;
  }
}


// ---------------- DISTANCE ----------------
function getDistanceMiles(lat1, lon1, lat2, lon2) {
  const R = 3958.8;
  const dLat = (lat2 - lat1) * Math.PI / 180;
  const dLon = (lon2 - lon1) * Math.PI / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * Math.PI / 180) *
    Math.cos(lat2 * Math.PI / 180) *
    Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

// ---------------- FILTER ----------------
function filterByRadius(businesses, centerLat, centerLon, radiusMiles) {
  return businesses
    .map(b => ({ ...b, distance: getDistanceMiles(centerLat, centerLon, b.lat, b.lon) }))
    .filter(b => b.distance <= radiusMiles)
    .sort((a, b) => a.distance - b.distance);
}

// ---------------- CSV ----------------
function saveToCSV(data, filename) {
  const headers = [
    "name","distance_miles","lat","lon","phone","website","email",
    "facebook","instagram","twitter","linkedin","has_socials",
    "instagram_followers","facebook_followers"
  ];

  const rows = data.map(b => [
    clean(b.tags?.name),
    b.distance.toFixed(2),
    b.lat,
    b.lon,
    clean(b.tags?.phone),
    clean(b.tags?.website || b.tags?.["contact:website"]),
    clean(b.tags?.email || b.tags?.["contact:email"]),
    clean(b.socials?.facebook),
    clean(b.socials?.instagram),
    clean(b.socials?.twitter),
    clean(b.socials?.linkedin),
    hasSocials(b),
    b.instagram_followers || 0,
    b.facebook_followers || 0
  ]);

  fs.writeFileSync(filename, [headers, ...rows].map(r => r.join(",")).join("\n"));
  console.log(`Saved: ${filename}`);
}

function clean(value) { return value ? `"${String(value).replace(/"/g, '""')}"` : ""; }

function hasSocials(business) {
  return (business.socials?.facebook || business.socials?.instagram || business.socials?.twitter || business.socials?.linkedin) ? "YES" : "NO";
}

// ---------------- CLI ARGS ----------------
function getArgs() {
  const args = process.argv.slice(2);
  const params = {};
  args.forEach(arg => {
    const [key, value] = arg.split("=");
    params[key.replace("--", "")] = value;
  });
  return params;
}

// ---------------- MAIN ----------------
async function run() {
  const args = getArgs();
  const lat = parseFloat(args.lat);
  const lon = parseFloat(args.lon);

  if (!lat || !lon) {
    console.log("Usage: node leadsearch1.js --lat=51.4 --lon=-0.75");
    return;
  }

  console.log("Fetching businesses...");
  const businesses = await fetchCleaningBusinesses(lat, lon, 50);
  console.log(`Total fetched: ${businesses.length}`);

  const browser = await puppeteer.launch({ headless: "new" });
  const page = await browser.newPage();
   page.setDefaultNavigationTimeout(15000);

  for (let i = 0; i < businesses.length; i++) {
  const b = businesses[i];

  const website = b.tags?.website || b.tags?.["contact:website"];
  b.socials = website ? await extractSocialsFromWebsite(website) : {};

  // Instagram followers
if (b.socials.instagram) {
  b.instagram_followers = await getInstagramFollowersApify(b.socials.instagram);

} else {

  const foundIG = await findInstagramFromName(b.tags?.name);

  if (foundIG) {
    console.log("Found IG via search:", foundIG);

    b.socials.instagram = foundIG;
    b.instagram_followers = await getInstagramFollowersApify(foundIG);

  } else {
    b.instagram_followers = 0;
  }
}

// Facebook followers
  if (b.socials.facebook) {
    // CHANGE THIS LINE:
    b.facebook_followers = await getFacebookFollowersApify(b.socials.facebook);
  } else {
    b.facebook_followers = 0;
  }

  console.log(
    `${b.tags?.name} → IG: ${b.instagram_followers}, FB: ${b.facebook_followers}`
  );

  await new Promise(r => setTimeout(r, 1000)); // IMPORTANT (avoid blocking)
}


//closeeeeee
await browser.close();  

  const radii = [10, 20, 30];
  for (let r of radii) {
    const results = filterByRadius(businesses, lat, lon, r);
    console.log(`${r} miles: ${results.length} businesses`);
    saveToCSV(results, `cleaning3_${r}mi.csv`);
    const top10 = results.slice(0, 10);
    console.log(`Top 10 within ${r} miles:`);
    top10.forEach(b => console.log(`${b.tags?.name || "N/A"} - ${b.distance.toFixed(2)} miles`));
    console.log("-----------");
  }
}

run();