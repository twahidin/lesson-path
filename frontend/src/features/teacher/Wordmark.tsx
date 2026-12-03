import { PRODUCT_NAME } from '../../lib/product'

/** The product wordmark: the Sora string beside a gradient rounded square. */
export function Wordmark() {
  return (
    <p className="wordmark">
      <span className="wordmark-mark" aria-hidden="true" />
      {PRODUCT_NAME}
    </p>
  )
}
