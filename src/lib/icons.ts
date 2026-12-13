import { createElement } from 'react'
import type { ComponentType } from 'react'
import {
  Book, Broom, Camera, Cube, Download, Eraser, Eye, Feather, Folder, Glasses, Key, Lock,
  Magnet, MusicNote2, Palette, Pin, PuzzlePiece, Receipt, Saved, Star, ToggleLeft, Windmill,
} from 'jiggicons-react'
import type { JiggiconComponent } from 'jiggicons-react'
import { Crop, Film, ListOrdered, RotateCw, Scaling, Scissors, Video } from 'lucide-react'

export type AppIcon = ComponentType<{
  size?: number | string
  className?: string
  'aria-hidden'?: boolean
}>

function withSound(Icon: JiggiconComponent): AppIcon {
  return function SoundIcon(props) {
    return createElement(Icon, { sound: true, ...props })
  }
}

export const icons: Record<string, AppIcon> = {
  AlignLeft: withSound(Receipt),
  Archive: withSound(Cube),
  AudioLines: withSound(MusicNote2),
  Combine: withSound(Magnet),
  Copy: withSound(Saved),
  Crop,
  Download: withSound(Download),
  Eraser: withSound(Eraser),
  FileText: withSound(Receipt),
  FileType2: withSound(Book),
  Film,
  FolderOpen: withSound(Folder),
  Image: withSound(Camera),
  Images: withSound(Palette),
  Info: withSound(Eye),
  ListOrdered,
  LockKeyhole: withSound(Lock),
  LockKeyholeOpen: withSound(Key),
  Minimize2: withSound(Feather),
  Repeat2: withSound(ToggleLeft),
  RotateCw,
  Scaling,
  ScanText: withSound(Glasses),
  Scissors,
  Sparkles: withSound(Star),
  Stamp: withSound(Pin),
  Trash2: withSound(Broom),
  Video,
  Wrench: withSound(PuzzlePiece),
  Windmill: withSound(Windmill),
}

export function iconFor(name: string): AppIcon {
  return icons[name] ?? icons.FileText!
}
