export default function LoadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <p className="error" role="alert">
      {message} <button type="button" className="linkish" onClick={onRetry}>Try again</button>
    </p>
  )
}
