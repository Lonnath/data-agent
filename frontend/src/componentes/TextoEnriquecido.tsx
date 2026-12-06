// Minimal, safe Markdown: paragraphs, **bold** and _italic_. React elements are built
// (never dangerouslySetInnerHTML), so text from the model cannot inject HTML.

function enLinea(texto: string) {
  return texto.split(/(\*\*[^*]+\*\*|_[^_]+_)/g).map((parte, i) => {
    if (parte.startsWith('**') && parte.endsWith('**')) return <strong key={i}>{parte.slice(2, -2)}</strong>
    if (parte.length > 2 && parte.startsWith('_') && parte.endsWith('_'))
      return <em key={i} className="tenue">{parte.slice(1, -1)}</em>
    return parte
  })
}

// No blinking cursor while the text arrives: the text simply
// appears. `escribiendo` only tells screen readers that it is not finished yet.
export function TextoEnriquecido({ texto, escribiendo = false }: { texto: string; escribiendo?: boolean }) {
  const parrafos = texto.trim().split(/\n{2,}/)
  return (
    <div className="texto-respuesta" aria-busy={escribiendo}>
      {parrafos.map((p, i) => (
        <p key={i}>{enLinea(p)}</p>
      ))}
    </div>
  )
}
