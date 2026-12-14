interface ConfirmActionDialogProps {
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmActionDialog({
  title,
  message,
  confirmLabel = 'Confirm Action',
  cancelLabel = 'Cancel',
  busy = false,
  onConfirm,
  onCancel,
}: ConfirmActionDialogProps) {
  return (
    <div
      className="confirm-dialog-banner"
      role="alertdialog"
      aria-labelledby="confirm-action-title"
      aria-describedby="confirm-action-desc"
    >
      <div className="confirm-dialog-body">
        <strong id="confirm-action-title">{title}</strong>
        <p id="confirm-action-desc" style={{ margin: '4px 0 0' }}>
          {message}
        </p>
      </div>
      <div className="confirm-dialog-actions">
        <button
          type="button"
          className="btn btn-sm"
          onClick={onCancel}
          disabled={busy}
        >
          {cancelLabel}
        </button>
        <button
          type="button"
          className="btn btn-sm btn-primary"
          onClick={onConfirm}
          disabled={busy}
        >
          {busy ? 'Processing...' : confirmLabel}
        </button>
      </div>
    </div>
  );
}
