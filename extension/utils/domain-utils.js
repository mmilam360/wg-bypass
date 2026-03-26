/**
 * Domain utility functions for WG Bypass extension.
 */

const KNOWN_TLDS = [
  "co.uk", "co.jp", "co.kr", "co.nz", "co.za", "co.in",
  "com.au", "com.br", "com.cn", "com.mx", "com.tw", "com.hk",
  "org.uk", "org.au", "net.au", "gov.uk", "ac.uk",
];

/**
 * Extract the root domain from a URL string.
 * Handles subdomains correctly (e.g., "mail.google.com" -> "google.com").
 */
function extractRootDomain(url) {
  try {
    let hostname;
    if (url.indexOf("://") > -1) {
      hostname = new URL(url).hostname;
    } else {
      hostname = url.split("/")[0];
    }

    hostname = hostname.toLowerCase().replace(/\.+$/, "");

    // Check if it's an IP address
    if (/^(\d{1,3}\.){3}\d{1,3}$/.test(hostname)) {
      return hostname;
    }

    // Check for known multi-part TLDs
    for (const tld of KNOWN_TLDS) {
      if (hostname.endsWith("." + tld)) {
        const parts = hostname.slice(0, -(tld.length + 1)).split(".");
        const domain = parts[parts.length - 1];
        return domain + "." + tld;
      }
    }

    // Standard extraction: take last two parts
    const parts = hostname.split(".");
    if (parts.length <= 2) {
      return hostname;
    }
    return parts.slice(-2).join(".");
  } catch (e) {
    return null;
  }
}

/**
 * Validate that a string is a plausible domain name.
 */
function validateDomain(domain) {
  if (!domain || typeof domain !== "string") return false;
  if (domain.length > 253) return false;

  // Allow IP addresses
  if (/^(\d{1,3}\.){3}\d{1,3}$/.test(domain)) return true;

  const domainRegex = /^([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$/;
  return domainRegex.test(domain);
}

/**
 * Sort an array of domain strings alphabetically by TLD then name.
 */
function sortDomains(domains) {
  return [...domains].sort((a, b) => {
    const partsA = a.split(".").reverse();
    const partsB = b.split(".").reverse();
    for (let i = 0; i < Math.max(partsA.length, partsB.length); i++) {
      const pa = partsA[i] || "";
      const pb = partsB[i] || "";
      const cmp = pa.localeCompare(pb);
      if (cmp !== 0) return cmp;
    }
    return 0;
  });
}

// Export for use in other extension scripts
if (typeof globalThis !== "undefined") {
  globalThis.DomainUtils = { extractRootDomain, validateDomain, sortDomains };
}
