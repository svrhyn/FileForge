import { AlignLeft, Archive, AudioLines, Combine, Copy, Crop, Download, Eraser, FileText, FileType2, Film, FolderOpen,
  Image, Images, Info, ListOrdered, LockKeyhole, LockKeyholeOpen, Minimize2, Repeat2, RotateCw, Scaling, ScanText,
  Scissors, Sparkles, Stamp, Trash2, Video, Wrench } from 'lucide-react'

export const icons = { AlignLeft, Archive, AudioLines, Combine, Copy, Crop, Download, Eraser, FileText, FileType2, Film, FolderOpen,
  Image, Images, Info, ListOrdered, LockKeyhole, LockKeyholeOpen, Minimize2, Repeat2, RotateCw, Scaling, ScanText,
  Scissors, Sparkles, Stamp, Trash2, Video, Wrench }

export function iconFor(name: string) {
  return icons[name as keyof typeof icons] || FileText
}
