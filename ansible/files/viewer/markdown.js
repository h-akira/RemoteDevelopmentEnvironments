// GitHub-style heading ids, because goldmark drops non-ASCII characters.
document.querySelectorAll('main :is(h1, h2, h3, h4, h5, h6)').forEach(h => {
  h.id = h.textContent.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-');
});
if (location.hash) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();

// Load Mermaid (about 3 MB) only when the page has a diagram.
const diagrams = document.querySelectorAll('code.language-mermaid');
if (diagrams.length) {
  const script = document.createElement('script');
  script.src = '/_viewer/mermaid.min.js';
  script.onload = () => {
    mermaid.initialize({ startOnLoad: false });
    mermaid.run({ nodes: diagrams });
  };
  document.head.append(script);
}
