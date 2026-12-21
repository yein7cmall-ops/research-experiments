// Six synchronous digital LIF cells. Verilog-2001; no board, clock or pin assumptions.
// One rising edge, one action in priority order:
//   rst         : clear everything, including all connections (assert before use).
//   clear_state : clear dynamic state only; retain all weights, including learned ones.
//   cfg_we      : write W[dst,src] (A=0 ... F=5); invalid addresses pause/no-op.
//   step_en     : advance one model tick, sampling stim and learn_en. Otherwise hold.
// For a reproducible replay: reset, load nonzero edges one per clock, then step.
// A connection uses the previous tick's spikes and the weight at the current step.
// All Q values are raw integers scaled by 16. No physical units are implied.
module spark_lif (
    input  wire              clk,
    input  wire              rst,
    input  wire              clear_state,
    input  wire              cfg_we,
    input  wire [2:0]        cfg_src,
    input  wire [2:0]        cfg_dst,
    input  wire signed [7:0] cfg_w_q,   // signed Q4.4; 0 disconnects, negative inhibits
    input  wire              step_en,
    input  wire [5:0]        stim,      // bit i adds +16 to cell i this tick
    input  wire              learn_en,  // optional local potentiation of B -> C only
    output reg  [5:0]        spikes,    // post-edge; bit 0=A ... bit 5=F
    output reg  [2:0]        population,// number firing this tick, 0..6
    output reg  [8:0]        wave_q,    // floor(3*old/4) + 16*population, <=384
    output reg  [23:0]       mem_q,     // post-reset V[i] in bits 4*i +: 4 (Q0.4)
    output wire signed [7:0] w_bc_q     // post-step weight, effective NEXT tick
);
    localparam integer BC = 2*6 + 1;
    reg signed [7:0] weight [0:35];
    assign w_bc_q = weight[BC];

    reg [5:0] next_spikes;
    reg [2:0] next_count;
    reg [23:0] next_mem;
    reg signed [11:0] acc;  // [-768, 789], includes leak and external input
    integer dst, src, k;
    always @* begin
        next_spikes = 6'b0;
        next_count = 3'd0;
        next_mem = 24'd0;
        for (dst = 0; dst < 6; dst = dst + 1) begin
            acc = $signed({8'd0, mem_q[4*dst +: 4]});
            acc = (acc * 12'sd3) >>> 2;
            if (stim[dst]) acc = acc + 12'sd16;
            // Sum all signed events BEFORE clamping; order does not affect the sum.
            for (src = 0; src < 6; src = src + 1)
                if (spikes[src]) acc = acc + $signed(weight[6*dst + src]);
            if (acc >= 12'sd16) begin
                next_spikes[dst] = 1'b1; // fire and hard-reset V to zero
                next_count = next_count + 3'd1;
            end else if (acc > 12'sd0) begin
                next_mem[4*dst +: 4] = acc[3:0];
            end
        end
    end

    wire [10:0] wave_x3 = {2'b0, wave_q} + {1'b0, wave_q, 1'b0};
    always @(posedge clk) begin
        if (rst || clear_state) begin
            spikes <= 6'd0;
            population <= 3'd0;
            wave_q <= 9'd0;
            mem_q <= 24'd0;
        end else if (!cfg_we && step_en) begin
            spikes <= next_spikes;
            population <= next_count;
            wave_q <= wave_x3[10:2] + {2'b0, next_count, 4'b0};
            mem_q <= next_mem;
        end
    end

    always @(posedge clk) begin
        if (rst) begin
            for (k = 0; k < 36; k = k + 1) weight[k] <= 8'sd0;
        end else if (!clear_state) begin
            if (cfg_we) begin
                if (cfg_src < 3'd6 && cfg_dst < 3'd6)
                    weight[6*cfg_dst + cfg_src] <= cfg_w_q;
            end else if (step_en && learn_en && spikes[1] && next_spikes[2]
                         && w_bc_q > 8'sd0 && w_bc_q < 8'sd16) begin
                // B(t-1) paired with C(t). No creation of missing edges.
                weight[BC] <= (w_bc_q >= 8'sd12) ? 8'sd16 : w_bc_q + 8'sd4;
            end
        end
    end
endmodule
