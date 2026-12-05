'use client'

/* Editing somebody else's card is a different act from deleting an abusive
 * one, so it asks in those terms and names whose card it is. */

export default function EditCard({ slug, name }: { slug: string; name: string }) {
  return (
    <form
      method="POST"
      action="/admin/mint"
      style={{ display: 'inline' }}
      onSubmit={e => {
        const ok = window.confirm(
          `Open "${name}" in the builder as its editor?\n\n` +
          'This is someone else’s published card. You will be able to change anything on it, ' +
          'and they are not told.\n\n' +
          'It also issues a new edit key, which retires the private edit link they were given at ' +
          'publish. Their PIN still works.',
        )
        if (!ok) e.preventDefault()
      }}
    >
      <input type="hidden" name="slug" value={slug} />
      <button type="submit" className="cc-chip" style={{ padding: '5px 10px', fontSize: '0.74rem' }}>
        Edit
      </button>
    </form>
  )
}
