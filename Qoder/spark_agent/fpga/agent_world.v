module agent_world(
    input  wire        clk,
    input  wire        rst,
    input  wire        step,
    input  wire        save,
    input  wire        restore,
    input  wire        alt,
    input  wire [1:0]  action,
    output wire [2:0]  sense,
    output wire        feedback,
    output reg  [15:0] tick,
    output reg  [7:0]  budget
);
    // Both instances advance the same two streams regardless of action or alt.
    localparam [86:0] RESET_STATE = {16'd0, 8'd244, 32'h13579bdf, 31'h53ac91e7};
    reg [86:0] saved_state;
    reg [31:0] world;
    reg [30:0] noise;

    // Xorshift32 for observations; a separate 31-bit LFSR for noise only.
    wire [31:0] x1 = world ^ (world << 13);
    wire [31:0] x2 = x1 ^ (x1 >> 17);
    wire [31:0] next_world = x2 ^ (x2 << 5);
    wire [30:0] next_noise = {noise[29:0], noise[30] ^ noise[27]};

    reg [2:0] cues;
    reg [7:0] cost;
    always @* begin
        case (action)
            2'd0: begin cues = world[2:0];   cost = 8'd2; end
            2'd1: begin cues = world[10:8];  cost = 8'd3; end
            2'd2: begin cues = world[22:20]; cost = 8'd4; end
            default: begin cues = world[30:28]; cost = 8'd1; end // rest
        endcase
    end

    // A failed observation costs one unit but cannot change the hidden target.
    wire funded = (budget >= cost);
    wire [7:0] debit = funded ? cost : 8'd1;
    wire [7:0] remaining = (budget >= debit) ? budget - debit : 8'd0;
    wire [8:0] refill = (tick[2:0] == 3'd0) ? 9'd1 : 9'd3;
    wire [8:0] replenished = {1'b0, remaining} + refill;
    assign sense = funded ? cues : 3'b000;

    wire a = cues[2];
    wire b = cues[1];
    wire c = cues[0];
    wire target0 = (tick >= 16'd192) ? (a ^ b) :
                   ((tick >= 16'd72) && alt) ? b : a;
    assign feedback = (action == 2'd0) ? target0 :
                      (action == 2'd1) ? (b ^ c) : noise[0];

    // Sample the combinational observation and feedback before this edge.
    always @(posedge clk) begin
        if (rst) begin
            {tick, budget, world, noise} <= RESET_STATE;
            saved_state <= RESET_STATE;
        end else if (restore) begin
            {tick, budget, world, noise} <= saved_state;
        end else if (save) begin
            saved_state <= {tick, budget, world, noise};
        end else if (step) begin
            // Once the common final law starts, rollover must not re-enter the intervention.
            // Restart at 192 (aligned to the 8-tick resource cycle) instead of zero.
            tick <= (tick == 16'hffff) ? 16'd192 : tick + 16'd1;
            budget <= replenished[8] ? 8'hff : replenished[7:0];
            world <= next_world;
            noise <= next_noise;
        end
    end
endmodule
