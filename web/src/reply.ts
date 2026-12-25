const NOT_SURE = /not sure|don'?t know|no idea|maybe|pata nah?i|nah?i pata|पता नह|नहीं पता|शायद|ಗೊತ್ತಿಲ್ಲ/
const NO = /(^| )(no|nope|nah?i|naa?|नहीं|नही|ना|न|illa|ಇಲ್ಲ)( |$)/
const YES = /(^| )(yes|yeah|yep|yup|haa?n?|ji|hai|हाँ|हां|हा|जी|है|यस|येस|howdu|ಹೌದು|ಇದೆ)( |$)/

/** What someone meant by "haan ji", "nahi hai" or "pata nahi". Undefined if we cannot tell. */
export function understand(said: string): boolean | null | undefined {
  const words = said.toLowerCase().replace(/[.,!?।'’]+/g, ' ').replace(/\s+/g, ' ').trim()
  if (NOT_SURE.test(words) || /don t know/.test(words)) return null
  if (NO.test(words) || /(^| )नो( |$)/.test(words)) return false
  if (YES.test(words)) return true
}
