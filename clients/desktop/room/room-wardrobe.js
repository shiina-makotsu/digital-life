const desktopStockingStart = {
  'underwear-veil': .34,
  'pajamas-shorts': .22,
  'pajamas-shirt': .34,
  'coat-punk': .22,
  'coat-knit': .23,
  'coat-mesh': 0,
}

function paintWardrobeRegion(ctx, art, [sx,sy,x,y,w,h]) {
  ctx.drawImage(art,sx,sy,w,h,x,y,w,h)
}

function paintDesktopTorso(ctx, pose, reflected) {
  const {id, art, parts} = pose.desktopWardrobe
  const view = roomNightwearView(pose,reflected)
  const visible = parts[pose.profile ? 'side' : view]
  const drapedBottom = ['underwear-bow','underwear-bone','coat-punk'].includes(id)
  const regions = {...visible, ...(view === 'front' && parts.scarf ? {scarf:parts.scarf} : {})}
  for (const [name,region] of Object.entries(regions)) {
    const draped = name === 'dress' || name === 'bottom' && drapedBottom
    const {vertices, rows, columns} = draped
      ? roomNightwearMesh(pose,view,'dress',region,roomNightwearPlane(pose,region),false)
      : roomNightwearTorso(pose,view,region,name === 'scarf')
    paintRoomGrid(ctx,art,region,vertices,rows,columns,.42)
  }
}

function paintDesktopHeadwear(ctx, pose, piece) {
  const {art, parts} = pose.desktopWardrobe
  const region = parts[piece]
  if (!region) return
  const [sx,sy,x,y,w,h] = region
  // Keep the brim and veil on the same head pivot as the original face.
  const side = pose.profile ? (piece === 'hat' ? 61 : 25) : 0
  ctx.drawImage(art,sx,sy,w,h,x+side,y,pose.profile && piece === 'veil' ? w*.85 : w,h)
}

function paintDesktopArm(ctx, pose, arm) {
  if (!pose.desktopWardrobe) return
  const {id, art, parts} = pose.desktopWardrobe
  if (parts.sleeve) {
    const [sx,sy,,start,w,h] = parts.sleeve
    const upper = roomNightArmSize.upper, fore = roomNightArmSize.fore
    const end = start+h
    const cuts = [0, 24, 60, upper-12, upper, upper+12, upper+42, upper+fore]
    const rows = [start, ...cuts.filter(row=>row>start && row<end), end]
    const up = clothAxis(arm.shoulder,arm.elbow), down = clothAxis(arm.elbow,arm.wrist)
    const angle = Math.atan2(up.y,up.x)
    const turn = Math.atan2(up.x*down.y-up.y*down.x,up.x*down.x+up.y*down.y)
    const vertices = rows.map(row=>{
      const center = row <= upper
        ? objectBlend(arm.shoulder,arm.elbow,row/upper)
        : objectBlend(arm.elbow,arm.wrist,(row-upper)/fore)
      const direction = angle+turn*objectEase((row-upper+16)/32)
      const radius = w*pose.scale/2
      const nx = radius*Math.sin(direction), ny = -radius*Math.cos(direction)
      return [objectPoint(center.x-nx,center.y-ny),objectPoint(center.x+nx,center.y+ny)]
    })
    paintRoomGrid(ctx,art,[sx,sy,0,0,w,h],vertices,rows.map(row=>row-start),[0,w],.36)
  }
  if (parts.cuff) {
    const direction = clothAxis(arm.elbow,arm.wrist)
    ctx.save()
    ctx.translate(arm.wrist.x,arm.wrist.y)
    ctx.rotate(Math.atan2(direction.y,direction.x)-Math.PI/2)
    ctx.scale(pose.scale,pose.scale)
    paintWardrobeRegion(ctx,art,parts.cuff)
    ctx.restore()
  }
  if (id === 'underwear-bow') {
    const band = objectBlend(arm.shoulder,arm.elbow,.39)
    paintDesktopBand(ctx,band,clothAxis(arm.shoulder,arm.elbow),pose.scale,32)
  }
}

function paintDesktopBand(ctx, point, axis, scale, width) {
  ctx.save()
  ctx.translate(point.x,point.y)
  ctx.rotate(Math.atan2(axis.y,axis.x)-Math.PI/2)
  ctx.scale(scale,scale)
  ctx.fillStyle = '#e9e0d4'
  ctx.strokeStyle = '#7c706c'
  ctx.lineWidth = 1.35
  ctx.beginPath()
  ctx.roundRect(-width/2,-2,width,5,2)
  ctx.fill()
  ctx.stroke()
  ctx.restore()
}

function paintDesktopLegDetails(ctx, pose, index, thigh, covered) {
  const {id, art, parts} = pose.desktopWardrobe
  const leg = pose.legs[index]
  if (parts.trouser) {
    const {rows,vertices:legMesh} = pose.trousers[index]
    const [,,,,w,h] = parts.trouser
    const fit = roomMeshBelow(rows,legMesh,.28)
    const vertices = index === 0 ? fit.vertices : fit.vertices.map(([left,right])=>[right,left])
    paintRoomGrid(ctx,art,parts.trouser,vertices,fit.rows.map(row=>(row-.28)*h/.72),[0,w],.37)
  }
  if (index === 0 && id === 'underwear-bow') {
    const {hip,knee} = pose.trousers[index]
    paintDesktopBand(ctx,objectBlend(hip,knee,.42),clothAxis(hip,knee),1,48)
  }
  const lace = roomDesktopWardrobeRegions['underwear-veil'].lace
  const decoration = parts.garter && index === 0 ? parts.garter
    : ['underwear-veil','pajamas-shorts','pajamas-shirt'].includes(id)
      ? [lace[0],lace[1],lace[2],Math.max(11,covered),lace[4],lace[5]] : null
  if (!decoration) return
  ctx.save()
  ctx.translate(thigh.from.x,thigh.from.y)
  ctx.rotate(thigh.angle)
  ctx.scale(1,thigh.axisScale)
  paintWardrobeRegion(ctx,art,decoration)
  ctx.restore()
}
