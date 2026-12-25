The 3D model behind the plain face (radio/dial.py) and its pop-ups
(radio/dialpops.py). The radio never runs any of this - it's here so a later
update can change the face. It needs Blender's Python module and a real computer.

1. Copy this folder to /home/claude/dial_model, with the radio's
   gwaltney_logo.png at /home/juge88/woodradio/ and Aeroflow-Regular.ttf at
   /root/.fonts/ (the logo is only used to shape shadows: it isn't in the pictures).
2. Python 3.11 with bpy 5.0.1, numpy, pillow and opencv-python-headless for the
   model; any newer Python with numpy, pillow and opencv for the rest.
3. python geom.py            where everything sits on the face
   python masks2.py          each part's outline
   python parts.py 64 day.plate day.name day.needle day.bottom day.on day.off day.corner \
       night.bare night.plate night.plateG night.name night.needle night.on night.off \
       night.corner night.g0 ... night.g9 night.g:
   and from Python: run("day.tray", 48); run("day.tray", 48, tag="0", empty=True)
   python pops.py 48 day.nbase night.nbase day.vbase day.vneedle night.vneedle mask.vneedle \
       and mask.note140 day.note140 night.note140 ... up to 460 in steps of 40
4. python bake.py; python bakepops.py      writes the pictures: put them in radio/dialparts/

scene.py   the materials, the light and the camera
parts.py   the face's parts        pops.py   the volume needle and the notes' plates
face2.py   the whole face in real light values, developed like a photo
