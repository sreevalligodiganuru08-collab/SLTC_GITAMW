// A certificate ID that opens the public verification page — the same page its QR code opens.
// Drafts are not verifiable yet, so they stay plain text.

export function verifyPath(certificateId) {
  return `/verify-certificate/${encodeURIComponent(certificateId)}`
}

export default function CertificateIdLink({ certificate, as: Tag = 'span' }) {
  const id = certificate?.certificate_id
  if (!id) return null
  if (certificate.status && !['published', 'revoked'].includes(certificate.status)) return <Tag>{id}</Tag>
  return (
    <a className="certificate-verify-link" href={verifyPath(id)} target="_blank" rel="noreferrer"
      title={certificate.verify_url ? `Verify online: ${certificate.verify_url}` : 'Open the public verification page'}>
      {id}
    </a>
  )
}
