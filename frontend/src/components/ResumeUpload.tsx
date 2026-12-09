import { ChangeEvent, FormEvent, useState } from 'react';
import { Upload } from 'lucide-react';

/** Props for the ResumeUpload component. */
interface ResumeUploadProps {
  onUpload: (file: File) => Promise<void>;
  uploading: boolean;
}

/** PDF resume upload form with client-side extension and 10 MB file size validation. */
export function ResumeUpload({ onUpload, uploading }: ResumeUploadProps) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setValidationError(null);
    const file = e.target.files?.[0] || null;
    if (!file) {
      setSelectedFile(null);
      return;
    }

    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setValidationError('Please select a PDF (.pdf) file.');
      setSelectedFile(null);
      return;
    }

    if (file.size > 10 * 1024 * 1024) {
      setValidationError('File size must be 10 MB or less.');
      setSelectedFile(null);
      return;
    }

    setSelectedFile(file);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setValidationError('Please choose a PDF resume to upload.');
      return;
    }
    await onUpload(selectedFile);
    setSelectedFile(null);
  };

  return (
    <form onSubmit={handleSubmit} className="card stack-md">
      <div>
        <h2 className="card-title">Upload Your Resume (PDF)</h2>
        <p className="page-subtitle">
          Upload your resume once. It will be extracted and automatically evaluated against all active jobs.
        </p>
      </div>

      {validationError && <div className="alert alert-error">{validationError}</div>}

      <div className="row-gap">
        <input
          type="file"
          accept=".pdf,application/pdf"
          onChange={handleFileChange}
          disabled={uploading}
        />

        <button
          type="submit"
          className="btn btn-primary"
          disabled={uploading || !selectedFile}
        >
          <Upload size={16} />
          {uploading ? 'Uploading...' : 'Upload Resume'}
        </button>
      </div>
    </form>
  );
}
