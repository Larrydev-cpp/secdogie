import SwiftUI
import SecDogieLife

/// Tab 3: Real 30-byte HippocampalAnchor (CRC-16-CCITT) codec & <=256 B zero-plaintext StatePulse inspector.
struct AnchorSyncView: View {
    @ObservedObject var store: SecDogieLifeStore

    private var p: TidalCoralPalette { store.palette }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                HStack(alignment: .bottom) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("30B 锚点同步")
                            .font(.system(size: 27, design: .serif))
                            .foregroundStyle(p.ink)
                        Text("云端仅中转加密脉搏与握手信号，明文强制 HTTP 400 拦截")
                            .font(.system(size: 13))
                            .foregroundStyle(p.inkMuted)
                    }
                    Spacer()
                }
                .padding(.bottom, 6)
                .overlay(alignment: .bottom) { Rectangle().fill(p.hairline).frame(height: 0.8) }

                // Action Row
                HStack(spacing: 14) {
                    Button {
                        store.mintAndVerifyAnchor()
                    } label: {
                        Text("铸造并校验 30B 锚点")
                            .font(.system(size: 13, weight: .medium))
                            .foregroundStyle(p.ink)
                            .padding(.bottom, 4)
                            .overlay(alignment: .bottom) {
                                Rectangle().fill(p.coral).frame(height: 1.4)
                            }
                    }
                    .buttonStyle(.plain)

                    Text("·").foregroundStyle(p.inkMuted)

                    Button {
                        store.syncWithEdgeNow()
                    } label: {
                        Text("立即同步边缘")
                            .font(.system(size: 13))
                            .foregroundStyle(p.inkSoft)
                    }
                    .buttonStyle(.plain)

                    Spacer()
                }

                // Compact StatePulse Card (<= 256 B)
                let pulseData = (try? store.latestPulse.encodedData()) ?? Data()
                let pulseJSON = String(data: pulseData, encoding: .utf8) ?? "{}"
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("StatePulse 紧凑脉搏")
                            .font(.system(size: 14, weight: .medium))
                            .foregroundStyle(p.ink)
                        Spacer()
                        Text("\(pulseData.count) B / 256 B")
                            .font(.system(size: 11, design: .monospaced))
                            .foregroundStyle(p.celadon)
                    }

                    Text(pulseJSON)
                        .font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(p.inkSoft)
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .fill(p.paperTint)
                                .overlay(RoundedRectangle(cornerRadius: 12).stroke(p.hairline, lineWidth: 0.8))
                        )
                        .textSelection(.enabled)
                }
                .padding(18)
                .background(cardBackground())

                // Exact 30-Byte HippocampalAnchor CRC-16-CCITT Card
                let raw = store.latestAnchorData
                let crcHex = String(format: "0x%04X", store.latestAnchorCRC)
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text("HippocampalAnchor · \(raw.count) B")
                            .font(.system(size: 14, weight: .medium))
                            .foregroundStyle(p.ink)
                        Spacer()
                        Text("CRC-16 \(crcHex) ✓")
                            .font(.system(size: 11, design: .monospaced))
                            .foregroundStyle(p.sage)
                    }

                    if raw.count == HippocampalAnchor30B.byteSize {
                        VStack(alignment: .leading, spacing: 8) {
                            HStack(spacing: 8) {
                                hexPill("FLAGS 2B", hex(raw[0..<2]))
                                hexPill("VER 4B", hex(raw[24..<28]))
                                hexPill("CRC16 2B", hex(raw[28..<30]))
                            }
                            hexPill("16K-RVQ 16B", hex(raw[2..<18]))
                            hexPill("HLC48 6B", hex(raw[18..<24]))
                        }
                    }

                    Text("2B 头标志 · 16B 16K-RVQ 坐标 · 6B 48位 HLC · 4B 世界版本 · 2B CRC-16")
                        .font(.system(size: 10.5, design: .monospaced))
                        .foregroundStyle(p.inkMuted)
                }
                .padding(18)
                .background(cardBackground())

                // Summary Strip
                VStack(alignment: .leading, spacing: 8) {
                    summaryRow("本地累计锚点", "\(store.totalAnchorCount) 条（\(store.totalAnchorCount * 30) B）")
                    Divider().overlay(p.hairline)
                    summaryRow("边缘信令状态", store.linkState.shortLabel)
                    Divider().overlay(p.hairline)
                    summaryRow("最近校验", store.lastSyncLabel)
                }
                .padding(18)
                .background(cardBackground())
            }
            .padding(.horizontal, 16)
            .padding(.top, 14)
            .padding(.bottom, 32)
        }
    }

    private func hexPill(_ label: String, _ value: String) -> some View {
        HStack(spacing: 6) {
            Text(label)
                .font(.system(size: 10, weight: .medium, design: .monospaced))
                .foregroundStyle(p.ink)
            Text(value)
                .font(.system(size: 10, design: .monospaced))
                .foregroundStyle(p.inkSoft)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 5)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(p.paperTint)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(p.hairline, lineWidth: 0.7))
        )
    }

    private func summaryRow(_ k: String, _ v: String) -> some View {
        HStack {
            Text(k)
                .font(.system(size: 13))
                .foregroundStyle(p.inkMuted)
            Spacer()
            Text(v)
                .font(.system(size: 12.5, design: .monospaced))
                .foregroundStyle(p.ink)
        }
    }

    private func hex(_ slice: Data.SubSequence) -> String {
        slice.map { String(format: "%02x", $0) }.joined()
    }

    private func cardBackground() -> some View {
        RoundedRectangle(cornerRadius: 18, style: .continuous)
            .fill(p.paperPure)
            .overlay(RoundedRectangle(cornerRadius: 18).stroke(p.hairline, lineWidth: 1))
            .shadow(color: p.shadowColor, radius: 10, y: 3)
    }
}
